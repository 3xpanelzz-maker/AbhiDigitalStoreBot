import os, json, logging, uuid, io
from urllib.parse import urlencode
import qrcode
from pathlib import Path
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, MessageHandler,
    ContextTypes, filters
)

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
UPI_ID = os.environ["UPI_ID"]
DATA_FILE = Path("store_data.json")
logging.basicConfig(level=logging.INFO)

def load_data():
    if DATA_FILE.exists():
        try:
            return json.loads(DATA_FILE.read_text())
        except Exception:
            pass
    return {"products": {}, "pending": {}}

data = load_data()
admin_steps = {}

def save():
    DATA_FILE.write_text(json.dumps(data, indent=2))

def is_admin(update):
    return update.effective_user and update.effective_user.id == ADMIN_ID

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [[InlineKeyboardButton("🛍️ Browse products", callback_data="catalog")]]
    await update.message.reply_text(
        "Welcome to Abhi Digital Store!\nChoose an option below.",
        reply_markup=InlineKeyboardMarkup(keyboard)
    )

async def admin_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return await update.message.reply_text("This command is for the store admin only.")
    await update.message.reply_text(
        "Admin commands:\n"
        "/addproduct - add a product (name → price → upload file)\n"
        "/products - list products\n"
        "/delete ID - delete a product\n"
        "/cancel - cancel product creation"
    )

async def addproduct(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return await update.message.reply_text("Admin only.")
    admin_steps[ADMIN_ID] = {"step": "name"}
    await update.message.reply_text("Send the product name. Use /cancel to stop.")

async def products(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return await update.message.reply_text("Admin only.")
    if not data["products"]:
        return await update.message.reply_text("No products yet. Use /addproduct.")
    lines = ["Your products:"]
    for pid, p in data["products"].items():
        lines.append(f'ID: {pid} | {p["name"]} | ₹{p["price"]}')
    await update.message.reply_text("\n".join(lines))

async def delete_product(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update):
        return await update.message.reply_text("Admin only.")
    if not context.args:
        return await update.message.reply_text("Usage: /delete PRODUCT_ID")
    pid = context.args[0]
    if data["products"].pop(pid, None):
        save()
        await update.message.reply_text(f"Deleted product {pid}.")
    else:
        await update.message.reply_text("Product ID not found.")

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if is_admin(update):
        admin_steps.pop(ADMIN_ID, None)
        await update.message.reply_text("Cancelled.")

async def catalog(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not data["products"]:
        return await query.edit_message_text("No products are available yet. Please check again later.")
    rows = []
    for pid, p in data["products"].items():
        rows.append([InlineKeyboardButton(
            f'{p["name"]} — ₹{p["price"]}', callback_data=f"buy:{pid}"
        )])
    await query.edit_message_text("🛍️ Abhi Digital Store\nChoose a product:", reply_markup=InlineKeyboardMarkup(rows))

async def buy(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    pid = q.data.split(":", 1)[1]
    p = data["products"].get(pid)
    if not p:
        return await q.edit_message_text("Sorry, this product is no longer available.")
    order_id = uuid.uuid4().hex[:8].upper()
    data["pending"][order_id] = {
        "buyer_id": q.from_user.id, "product_id": pid, "status": "awaiting_payment"
    }
    save()
    # Build a product-specific UPI QR with amount and order reference.
    params = {
        "pa": UPI_ID,
        "pn": "Abhi Digital Store",
        "am": f'{float(p["price"]):.2f}',
        "cu": "INR",
        "tn": f'Order {order_id} - {p["name"]}'[:80],
    }
    upi_uri = "upi://pay?" + urlencode(params)
    qr = qrcode.QRCode(box_size=8, border=3)
    qr.add_data(upi_uri)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    qr_file = io.BytesIO()
    qr_file.name = f"upi-{order_id}.png"
    image.save(qr_file, format="PNG")
    qr_file.seek(0)
    await context.bot.send_photo(
        chat_id=q.from_user.id,
        photo=qr_file,
        caption=(
            f'Order: {order_id}\\nProduct: {p["name"]}\\n'
            f'Amount: ₹{float(p["price"]):.2f}\\n\\n'
            f'Scan this QR with a UPI app, or pay to: {UPI_ID}\\n'
            "Before paying, verify the payee name and amount in your UPI app.\\n\\n"
            "After payment, send the payment screenshot here. Delivery happens only "
            "after the store admin verifies the payment in their UPI app."
        )
    )

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not user:
        return

    # Admin product creation flow
    if user.id == ADMIN_ID and ADMIN_ID in admin_steps:
        step = admin_steps[ADMIN_ID]
        msg = update.message
        if step["step"] == "name":
            step["name"] = (msg.text or "").strip()
            if not step["name"]:
                return await msg.reply_text("Please send a text product name.")
            step["step"] = "price"
            return await msg.reply_text("Now send the price in INR (numbers only).")
        if step["step"] == "price":
            try:
                price = float((msg.text or "").strip())
                if price <= 0: raise ValueError()
            except Exception:
                return await msg.reply_text("Please send a valid amount, e.g. 199")
            step["price"] = price
            step["step"] = "file"
            return await msg.reply_text("Now upload the digital product file (document, video, audio, or photo).")
        if step["step"] == "file":
            media_type, file_id = None, None
            if msg.document:
                media_type, file_id = "document", msg.document.file_id
            elif msg.video:
                media_type, file_id = "video", msg.video.file_id
            elif msg.audio:
                media_type, file_id = "audio", msg.audio.file_id
            elif msg.photo:
                media_type, file_id = "photo", msg.photo[-1].file_id
            else:
                return await msg.reply_text("Please upload a document, video, audio, or photo.")
            pid = uuid.uuid4().hex[:6].upper()
            data["products"][pid] = {
                "name": step["name"], "price": step["price"],
                "media_type": media_type, "file_id": file_id
            }
            save()
            admin_steps.pop(ADMIN_ID, None)
            return await msg.reply_text(f'Product added!\nID: {pid}\nName: {step["name"]}\nPrice: ₹{step["price"]}')

    # Customer payment screenshot flow
    if update.message and update.message.photo:
        candidates = [
            (oid, order) for oid, order in data["pending"].items()
            if order["buyer_id"] == user.id and order["status"] == "awaiting_payment"
        ]
        if not candidates:
            return await update.message.reply_text("I couldn't find an unpaid order for this account. Browse products to place an order.")
        oid, order = candidates[-1]
        order["status"] = "verification_pending"
        save()
        p = data["products"].get(order["product_id"], {})
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton("✅ Approve & deliver", callback_data=f"approve:{oid}"),
            InlineKeyboardButton("❌ Reject", callback_data=f"reject:{oid}")
        ]])
        await context.bot.send_photo(
            chat_id=ADMIN_ID, photo=update.message.photo[-1].file_id,
            caption=f"Payment verification\nOrder: {oid}\nCustomer ID: {user.id}\n"
                    f'Product: {p.get("name", "Deleted product")}\nAmount: ₹{p.get("price", "?")}',
            reply_markup=keyboard
        )
        return await update.message.reply_text("Payment screenshot received. Your order is awaiting admin verification.")

    if update.message:
        await update.message.reply_text("Use /start to browse products.")

async def review_order(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != ADMIN_ID:
        return await q.answer("Admin only.", show_alert=True)
    action, oid = q.data.split(":", 1)
    order = data["pending"].get(oid)
    if not order or order["status"] != "verification_pending":
        return await q.edit_message_caption((q.message.caption or "") + "\n\nThis order is no longer pending.")
    if action == "reject":
        order["status"] = "rejected"
        save()
        await context.bot.send_message(order["buyer_id"], f"Payment for order {oid} was not approved. Please contact store support.")
        return await q.edit_message_caption((q.message.caption or "") + "\n\n❌ Rejected.")
    product = data["products"].get(order["product_id"])
    if not product:
        return await q.edit_message_caption((q.message.caption or "") + "\n\nProduct missing; cannot deliver.")
    order["status"] = "approved"
    save()
    buyer = order["buyer_id"]
    caption = f'Your purchase is ready: {product["name"]}'
    if product["media_type"] == "document":
        await context.bot.send_document(buyer, product["file_id"], caption=caption)
    elif product["media_type"] == "video":
        await context.bot.send_video(buyer, product["file_id"], caption=caption)
    elif product["media_type"] == "audio":
        await context.bot.send_audio(buyer, product["file_id"], caption=caption)
    else:
        await context.bot.send_photo(buyer, product["file_id"], caption=caption)
    await q.edit_message_caption((q.message.caption or "") + "\n\n✅ Approved and delivered.")

def main():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_help))
    app.add_handler(CommandHandler("addproduct", addproduct))
    app.add_handler(CommandHandler("products", products))
    app.add_handler(CommandHandler("delete", delete_product))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(CallbackQueryHandler(catalog, pattern="^catalog$"))
    app.add_handler(CallbackQueryHandler(buy, pattern="^buy:"))
    app.add_handler(CallbackQueryHandler(review_order, pattern="^(approve|reject):"))
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, handle_message))
    app.run_polling()

if __name__ == "__main__":
    main()