from django.conf import settings

from shop.cart import Cart


def site_context(request):
    cart = Cart(request)
    return {
        "site_brand": "Punto Marma",
        "site_tagline": "Terapias corporales, masajes y bienestar consciente en Chile",
        "cart": cart,
        "cart_count": cart.total_items_count,
        "mock_payment_enabled": getattr(settings, "MOCK_PAYMENT", True),
    }

