# Abhi Digital Store Telegram Bot

Includes product catalogue, product-specific UPI QR codes, payment screenshot submission,
admin approval/rejection, and digital file delivery after approval.

## Render environment variables
- BOT_TOKEN: your private BotFather token
- ADMIN_ID: 6327738710
- UPI_ID: 6294882629@fam

Keep the GitHub repository private and never publish BOT_TOKEN.

## Admin commands
- /admin
- /addproduct
- /products
- /delete PRODUCT_ID
- /cancel

## Payment note
The QR contains the UPI ID, exact product amount, and order reference. It does NOT verify
payment automatically. The admin must confirm the transaction in their UPI app before
approving delivery. For automatic verification, integrate a payment gateway and verify
its signed server-side payment webhooks.
