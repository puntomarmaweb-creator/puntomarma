from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render

from .models import Post


def post_list(request):
    qs = Post.objects.published()
    paginator = Paginator(qs, 9)
    page_obj = paginator.get_page(request.GET.get("page"))
    return render(
        request,
        "blog/post_list.html",
        {
            "page_obj": page_obj,
            "posts": page_obj.object_list,
        },
    )


def post_detail(request, slug: str):
    post = get_object_or_404(Post.objects.published(), slug=slug)
    recent_posts = Post.objects.published().exclude(pk=post.pk)[:3]
    return render(
        request,
        "blog/post_detail.html",
        {
            "post": post,
            "recent_posts": recent_posts,
        },
    )

