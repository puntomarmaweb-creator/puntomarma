from django.conf import settings

from shop.cart import Cart


def site_context(request):
    cart = Cart(request)
    return {
        "site_brand": "Punto Marma",
        "site_subtitle": "Terapias · Ayurveda · Bienestar",
        "site_tagline": "Terapias corporales, bienestar ayurvédico y autocuidado consciente en Chile",
        "instagram_url": "https://www.instagram.com/",
        "instagram_handle": "@espacio.bienestar",
        "cart": cart,
        "cart_count": cart.total_items_count,
        "mock_payment_enabled": getattr(settings, "MOCK_PAYMENT", True),
    }
