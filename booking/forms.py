from django import forms

from .models import Service


class BookingPublicForm(forms.Form):
    service = forms.ModelChoiceField(
        label="Servicio / Terapia",
        queryset=Service.objects.none(),
        empty_label=None,
    )
    date = forms.DateField(
        label="Fecha",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    start_time = forms.TimeField(
        label="Bloque horario",
        input_formats=["%H:%M", "%H:%M:%S"],
    )
    customer_name = forms.CharField(
        label="Nombre y apellido",
        max_length=150,
        required=True,
        widget=forms.TextInput(attrs={"placeholder": "Ej: Camila Rojas"}),
    )
    customer_email = forms.EmailField(
        label="Correo electrónico",
        required=True,
        widget=forms.EmailInput(attrs={"placeholder": "camila@ejemplo.cl"}),
    )
    customer_phone = forms.CharField(
        label="Teléfono / WhatsApp",
        max_length=40,
        required=True,
        widget=forms.TextInput(attrs={"placeholder": "+56 9 1234 5678"}),
    )
    notes = forms.CharField(
        label="Notas o motivo de consulta (opcional)",
        required=False,
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "Indica zonas de tensión, embarazo, alergias o preferencias...",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["service"].queryset = Service.objects.active()
