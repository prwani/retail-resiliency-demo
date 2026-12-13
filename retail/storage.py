"""Synthetic catalog and shared input contracts."""

PRODUCTS = [
    ("headphones", "Studio headphones", "Sound, without the noise.", "Electronics", 12900, 24, "headphones"),
    ("backpack", "Everyday backpack", "A little room for everything.", "Everyday", 7900, 18, "backpack"),
    ("speaker", "Portable speaker", "Small footprint. Big feeling.", "Electronics", 5900, 32, "speaker"),
    ("bottle", "Thermal bottle", "Your daily refill, reimagined.", "Everyday", 3400, 40, "bottle"),
    ("lamp", "Arc desk lamp", "Make room for brighter ideas.", "Home", 8900, 12, "lamp"),
    ("keyboard", "Mechanical keyboard", "Find your flow, one key at a time.", "Electronics", 9900, 16, "keyboard"),
]


class Problem(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message
        super().__init__(message)


def validate_cart(cart):
    if not isinstance(cart, list) or not 1 <= len(cart) <= 6:
        raise Problem(400, "invalid_cart", "Choose between one and six different products.")
    result, seen = [], set()
    for item in cart:
        if not isinstance(item, dict):
            raise Problem(400, "invalid_cart", "Each cart item needs a product and quantity.")
        sku, qty = item.get("id"), item.get("quantity")
        if not isinstance(sku, str) or sku in seen or type(qty) is not int or not 1 <= qty <= 10:
            raise Problem(400, "invalid_cart", "Use unique products and quantities from 1 to 10.")
        seen.add(sku)
        result.append({"id": sku, "quantity": qty})
    return sorted(result, key=lambda x: x["id"])
