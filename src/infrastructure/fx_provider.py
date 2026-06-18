from decimal import Decimal

FX_RATES = {
    ("USD", "EUR"): Decimal("0.92"),
    ("EUR", "USD"): Decimal("1.09"),
    ("USD", "GBP"): Decimal("0.80"),
    ("GBP", "USD"): Decimal("1.25"),
    ("USD", "XAF"): Decimal("610.00"),
    ("XAF", "USD"): Decimal("0.0016"),
    ("USD", "XOF"): Decimal("610.00"),
    ("XOF", "USD"): Decimal("0.0016"),
    ("USD", "NGN"): Decimal("1500.00"),
    ("NGN", "USD"): Decimal("0.00067"),
    ("USD", "KES"): Decimal("130.00"),
    ("KES", "USD"): Decimal("0.0077"),
    ("USD", "GHS"): Decimal("14.50"),
    ("GHS", "USD"): Decimal("0.069"),
}


def get_exchange_rate(from_currency: str, to_currency: str) -> Decimal:
    from_curr = from_currency.upper()
    to_curr = to_currency.upper()
    if from_curr == to_curr:
        return Decimal("1.00")
    
    pair = (from_curr, to_curr)
    if pair in FX_RATES:
        return FX_RATES[pair]
        
    inverse_pair = (to_curr, from_curr)
    if inverse_pair in FX_RATES:
        return (Decimal("1.00") / FX_RATES[inverse_pair]).quantize(Decimal("0.000001"))
        
    if from_curr != "USD" and to_curr != "USD":
        rate_to_usd = get_exchange_rate(from_curr, "USD")
        rate_from_usd = get_exchange_rate("USD", to_curr)
        return (rate_to_usd * rate_from_usd).quantize(Decimal("0.000001"))
        
    raise ValueError(f"Exchange rate from {from_currency} to {to_currency} not found")


def convert_currency(amount: Decimal, from_currency: str, to_currency: str) -> Decimal:
    rate = get_exchange_rate(from_currency, to_currency)
    return (amount * rate).quantize(Decimal("0.01"))
