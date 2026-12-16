from django import forms


class CheckoutForm(forms.Form):
    customer_name = forms.CharField(
        label="Nombre completo",
        max_length=150,
        widget=forms.TextInput(attrs={"placeholder": "Ej: Valentina Muñoz"}),
    )
    customer_email = forms.EmailField(
        label="Correo electrónico",
        widget=forms.EmailInput(attrs={"placeholder": "valentina@ejemplo.cl"}),
    )
    customer_phone = forms.CharField(
        label="Teléfono / WhatsApp",
        max_length=40,
        widget=forms.TextInput(attrs={"placeholder": "+56 9 8765 4321"}),
    )
    shipping_address = forms.CharField(
        label="Dirección de despacho o nota de retiro en consulta",
        max_length=280,
        required=False,
        widget=forms.TextInput(
            attrs={"placeholder": "Calle, número, depto, comuna (o indicar 'Retiro en consulta')"}
        ),
    )
    notes = forms.CharField(
        label="Notas adicionales (opcional)",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )

    def __init__(self, *args, require_shipping: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        if require_shipping:
            self.fields["shipping_address"].required = True

