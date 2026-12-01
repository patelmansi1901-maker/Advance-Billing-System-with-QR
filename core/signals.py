
"""
Invoice QR codes are generated dynamically in the invoice
preview/PDF views. The Invoice model does not store a qr_code field.

Therefore, no post_save QR signal is required.
"""
