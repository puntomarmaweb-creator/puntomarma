from django.db import models
from django.urls import reverse
from django.utils import timezone

from core.utils import generate_unique_slug


class PostQuerySet(models.QuerySet):
    def published(self):
        return self.filter(status=Post.Status.PUBLISHED)

    def drafts(self):
        return self.filter(status=Post.Status.DRAFT)


class Post(models.Model):
    class Status(models.TextChoices):
        DRAFT = "borrador", "Borrador"
        PUBLISHED = "publicado", "Publicado"

    title = models.CharField("Título", max_length=200)
    slug = models.SlugField("Slug URL", max_length=200, unique=True, blank=True)
    excerpt = models.TextField(
        "Resumen / Extracto",
        max_length=420,
        help_text="Breve introducción que se muestra en listados y portada.",
    )
    content = models.TextField("Contenido")
    cover_image = models.ImageField(
        "Imagen de portada",
        upload_to="blog/covers/",
        blank=True,
        null=True,
    )
    status = models.CharField(
        "Estado",
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    created_at = models.DateTimeField("Fecha de creación", auto_now_add=True)
    updated_at = models.DateTimeField("Última actualización", auto_now=True)
    published_at = models.DateTimeField(
        "Fecha de publicación",
        blank=True,
        null=True,
        db_index=True,
    )

    objects = PostQuerySet.as_manager()

    class Meta:
        verbose_name = "Artículo"
        verbose_name_plural = "Artículos"
        ordering = ["-published_at", "-created_at"]

    def __str__(self) -> str:
        return self.title

    @property
    def is_published(self) -> bool:
        return self.status == self.Status.PUBLISHED

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = generate_unique_slug(self, self.title)
        if self.status == self.Status.PUBLISHED and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def toggle_status(self) -> None:
        if self.status == self.Status.PUBLISHED:
            self.status = self.Status.DRAFT
        else:
            self.status = self.Status.PUBLISHED
            if not self.published_at:
                self.published_at = timezone.now()
        self.save(update_fields=["status", "published_at", "updated_at"])

    def get_absolute_url(self) -> str:
        return reverse("blog:detail", kwargs={"slug": self.slug})

