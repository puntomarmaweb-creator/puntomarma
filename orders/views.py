from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from payments.services import PaymentGatewayError, initiate_payment
from shop.cart import Cart
from .forms import CheckoutForm
from .models import Order
from .services import OrderDomainError, create_order, expire_stale_orders


def checkout_view(request):
    """Checkout exclusivo para compras de productos del carrito de la tienda."""
    expire_stale_orders()
    cart = Cart(request)
    if cart.is_empty:
        messages.info(request, "Tu carrito de tienda está vacío. Agrega productos para continuar.")
        return redirect("shop:list")

    product_entries = cart.get_product_entries()

    if request.method == "POST":
        form = CheckoutForm(request.POST, require_shipping=True)
        if form.is_valid():
            product_items = [
                {"product_id": entry["product"].id, "quantity": entry["quantity"]}
                for entry in product_entries
            ]
            try:
                order = create_order(
                    customer_name=form.cleaned_data["customer_name"],
                    customer_email=form.cleaned_data["customer_email"],
                    customer_phone=form.cleaned_data["customer_phone"],
                    shipping_address=form.cleaned_data.get("shipping_address", ""),
                    notes=form.cleaned_data.get("notes", ""),
                    product_items=product_items,
                )
                cart.clear()
                payment = initiate_payment(order, request)
                return redirect(payment.redirect_url)
            except (OrderDomainError, PaymentGatewayError) as exc:
                messages.error(request, str(exc))
    else:
        form = CheckoutForm(require_shipping=True)

    return render(
        request,
        "orders/checkout.html",
        {
            "form": form,
            "product_entries": product_entries,
            "require_shipping": True,
        },
    )


def order_detail(request, order_uuid):
    expire_stale_orders()
    order = get_object_or_404(
        Order.objects.prefetch_related(
            "items",
            "items__product",
            "items__appointment",
            "items__appointment__service",
        ),
        uuid=order_uuid,
    )
    return render(request, "orders/order_detail.html", {"order": order})
