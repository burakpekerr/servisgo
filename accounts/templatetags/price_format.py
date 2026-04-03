from django import template

register = template.Library()

@register.filter
def tl_format(value):
    try:
        value = float(value)
        value = int(round(value))
        formatted = f"{value:,}".replace(",", ".")
        return f"{formatted} TL"
    except (ValueError, TypeError):
        return value