from django.shortcuts import render

from blog.models import Post
from booking.models import Service
from shop.models import Product


def home(request):
    featured_services = list(Service.objects.active().filter(is_featured=True)[:3])
    if len(featured_services) < 3:
        existing_ids = [s.id for s in featured_services]
        extra = Service.objects.active().exclude(id__in=existing_ids)[: 3 - len(featured_services)]
        featured_services.extend(extra)

    featured_products = list(Product.objects.active().filter(is_featured=True)[:4])
    if len(featured_products) < 4:
        existing_ids = [p.id for p in featured_products]
        extra = Product.objects.active().exclude(id__in=existing_ids)[: 4 - len(featured_products)]
        featured_products.extend(extra)

    latest_posts = Post.objects.published()[:3]

    return render(
        request,
        "core/home.html",
        {
            "featured_services": featured_services,
            "featured_products": featured_products,
            "latest_posts": latest_posts,
        },
    )

