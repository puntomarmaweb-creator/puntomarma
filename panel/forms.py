from django import forms

from blog.models import Post
from blog.sanitizers import sanitize_blog_html
from booking.models import BlockedSlot, Service, WeeklyAvailability
from shop.models import Product


class PostForm(forms.ModelForm):
    class Meta:
        model = Post
        fields = ["title", "slug", "excerpt", "content", "cover_image", "status"]
        widgets = {
            "excerpt": forms.Textarea(attrs={"rows": 3}),
            "content": forms.Textarea(attrs={"rows": 12}),
        }
        help_texts = {
            "slug": "Opcional: si lo dejas vacío se genera automáticamente desde el título.",
        }

    def clean_content(self):
        raw = self.cleaned_data.get("content", "")
        cleaned = sanitize_blog_html(raw)
        if not cleaned:
            raise forms.ValidationError("El contenido del artículo no puede estar vacío.")
        return cleaned


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ["name", "slug", "description", "price", "stock", "image", "is_active", "is_featured"]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 5}),
        }
        help_texts = {
            "slug": "Opcional: se genera automáticamente si se deja en blanco.",
        }


class ServiceForm(forms.ModelForm):
    class Meta:
        model = Service
        fields = [
            "name",
            "slug",
            "description",
            "duration_minutes",
            "buffer_minutes",
            "price",
            "image",
            "is_active",
            "is_featured",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 4}),
        }


class WeeklyAvailabilityForm(forms.ModelForm):
    class Meta:
        model = WeeklyAvailability
        fields = ["weekday", "start_time", "end_time", "is_active"]
        widgets = {
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
        }


class BlockedSlotForm(forms.ModelForm):
    class Meta:
        model = BlockedSlot
        fields = ["start_date", "end_date", "is_full_day", "start_time", "end_time", "reason"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
            "start_time": forms.TimeInput(attrs={"type": "time"}),
            "end_time": forms.TimeInput(attrs={"type": "time"}),
            "reason": forms.TextInput(attrs={"placeholder": "Ej: Feriado, vacaciones, trámite..."}),
        }

