from django.conf import settings

from shop.cart import Cart


def site_context(request):
    cart = Cart(request)
    return {
        "site_brand": "Punto Marma",
        "site_subtitle": "Enfermería · Ayurveda",
        "site_tagline": "Enfermería integrativa, medicina Ayurveda y terapias corporales en Chile",
        "instagram_url": "https://www.instagram.com/tania.enfermeria.ayurveda/",
        "instagram_handle": "@tania.enfermeria.ayurveda",
        "cart": cart,
        "cart_count": cart.total_items_count,
        "mock_payment_enabled": getattr(settings, "MOCK_PAYMENT", True),
    }
