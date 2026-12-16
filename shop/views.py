from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .cart import Cart, CartValidationError
from .models import Product


def product_list(request):
    products = Product.objects.active()
    return render(request, "shop/product_list.html", {"products": products})


def product_detail(request, slug: str):
    product = get_object_or_404(Product.objects.active(), slug=slug)
    related_products = Product.objects.active().exclude(pk=product.pk)[:3]
    return render(
        request,
        "shop/product_detail.html",
        {
            "product": product,
            "related_products": related_products,
        },
    )


def cart_detail(request):
    cart = Cart(request)
    product_entries = cart.get_product_entries()
    return render(
        request,
        "shop/cart_detail.html",
        {
            "product_entries": product_entries,
        },
    )


@require_POST
def cart_add(request, product_id: int):
    product = get_object_or_404(Product, pk=product_id)
    cart = Cart(request)
    try:
        quantity = max(1, int(request.POST.get("quantity", "1")))
    except ValueError:
        quantity = 1

    feedback_msg = ""
    feedback_level = "success"
    try:
        cart.add_product(product, quantity=quantity, override_quantity=False)
        feedback_msg = f"Se agregó «{product.name}» a tu carrito de tienda."
        if request.headers.get("HX-Request") != "true":
            messages.success(request, feedback_msg)
    except CartValidationError as exc:
        feedback_msg = str(exc)
        feedback_level = "warning"
        if request.headers.get("HX-Request") != "true":
            messages.warning(request, feedback_msg)

    if request.headers.get("HX-Request") == "true":
        return render(
            request,
            "shop/partials/cart_feedback_oob.html",
            {
                "cart_count": cart.total_items_count,
                "feedback_msg": feedback_msg,
                "feedback_level": feedback_level,
            },
        )

    next_url = request.POST.get("next") or ""
    if next_url.startswith("/"):
        return redirect(next_url)
    return redirect("shop:cart_detail")


@require_POST
def cart_update(request, product_id: int):
    product = get_object_or_404(Product, pk=product_id)
    cart = Cart(request)
    try:
        quantity = int(request.POST.get("quantity", "1"))
    except ValueError:
        quantity = 1

    try:
        if quantity <= 0:
            cart.remove_product(product.id)
            messages.info(request, f"Se quitó «{product.name}» del carrito.")
        else:
            cart.add_product(product, quantity=quantity, override_quantity=True)
            messages.success(request, f"Cantidad actualizada para «{product.name}».")
    except CartValidationError as exc:
        messages.warning(request, str(exc))

    return redirect("shop:cart_detail")


@require_POST
def cart_remove(request, product_id: int):
    cart = Cart(request)
    cart.remove_product(product_id)
    messages.info(request, "Producto eliminado del carrito.")
    return redirect("shop:cart_detail")
