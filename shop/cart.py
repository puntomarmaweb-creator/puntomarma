"""Carrito en sesión exclusivo para productos de la tienda con validación de stock."""
from django.conf import settings

from core.utils import format_clp
from shop.models import Product


class CartValidationError(Exception):
    """Error de validación al agregar o actualizar productos del carrito."""


class Cart:
    def __init__(self, request):
        self.session = request.session
        cart_data = self.session.get(settings.CART_SESSION_ID)
        if not isinstance(cart_data, dict) or "products" not in cart_data:
            cart_data = {"products": {}}
            self.session[settings.CART_SESSION_ID] = cart_data
        elif "booking" in cart_data:
            cart_data.pop("booking", None)
            self.session.modified = True
        self.data = cart_data

    def save(self) -> None:
        self.session[settings.CART_SESSION_ID] = self.data
        self.session.modified = True

    def add_product(self, product: Product, quantity: int = 1, override_quantity: bool = False) -> int:
        if not product.is_active:
            raise CartValidationError("Este producto ya no se encuentra disponible.")
        if product.stock <= 0:
            raise CartValidationError(f"«{product.name}» se encuentra temporalmente sin stock.")

        pid = str(product.id)
        current_qty = int(self.data["products"].get(pid, {}).get("quantity", 0))
        target_qty = int(quantity) if override_quantity else current_qty + int(quantity)

        if target_qty <= 0:
            self.remove_product(product.id)
            return 0

        if target_qty > product.stock:
            raise CartValidationError(
                f"Solo quedan {product.stock} unidad(es) disponibles de «{product.name}»."
            )

        self.data["products"][pid] = {"quantity": target_qty}
        self.save()
        return target_qty

    def remove_product(self, product_id: int | str) -> None:
        pid = str(product_id)
        if pid in self.data["products"]:
            del self.data["products"][pid]
            self.save()

    def get_product_entries(self) -> list[dict]:
        """Devuelve ítems de producto hidratados desde BD, ajustando si el stock cambió."""
        product_ids = [int(pid) for pid in self.data["products"].keys() if str(pid).isdigit()]
        products_by_id = {
            p.id: p for p in Product.objects.filter(id__in=product_ids, is_active=True)
        }
        entries = []
        mutated = False

        for pid_str in list(self.data["products"].keys()):
            pid = int(pid_str) if pid_str.isdigit() else -1
            product = products_by_id.get(pid)
            if not product or product.stock <= 0:
                del self.data["products"][pid_str]
                mutated = True
                continue

            qty = int(self.data["products"][pid_str].get("quantity", 1))
            if qty > product.stock:
                qty = product.stock
                self.data["products"][pid_str]["quantity"] = qty
                mutated = True

            subtotal = product.price * qty
            entries.append(
                {
                    "product": product,
                    "quantity": qty,
                    "unit_price": product.price,
                    "subtotal": subtotal,
                    "formatted_subtotal": format_clp(subtotal),
                }
            )

        if mutated:
            self.save()
        return entries

    @property
    def total_items_count(self) -> int:
        return sum(item["quantity"] for item in self.get_product_entries())

    @property
    def products_subtotal(self) -> int:
        return sum(item["subtotal"] for item in self.get_product_entries())

    @property
    def total_amount(self) -> int:
        return self.products_subtotal

    @property
    def formatted_total(self) -> str:
        return format_clp(self.total_amount)

    @property
    def is_empty(self) -> bool:
        return self.total_items_count == 0

    def clear(self) -> None:
        self.data = {"products": {}}
        self.save()
