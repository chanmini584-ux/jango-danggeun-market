from django.shortcuts import render
from django.shortcuts import (
    render,
    redirect,
    get_object_or_404,
)

from django.contrib.auth import (
    authenticate,
    login,
    logout,
)

from django.contrib import messages

from .forms import SignUpForm
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import F, Q
from .models import (
    Product,
    Wishlist,
    ChatRoom,
    Bid,
)
from .auction import BidError, place_bid, settle_auction, settle_due_auctions, snapshot
from django.http import JsonResponse
from .forms import ProductForm
from .storage import upload_product_image, ImageUploadError
from django.views.decorators.http import require_POST

# Create your views here.
def main(request):
    return product_list(request)

def signup(request):

    if request.user.is_authenticated:

        return redirect(
            "main"
        )


    if request.method == "POST":

        form = SignUpForm(
            request.POST
        )

        if form.is_valid():

            user = form.save()

            login(
                request,
                user
            )

            return redirect(
                "main"
            )

    else:

        form = SignUpForm()


    return render(
        request,
        "market/signup.html",
        {
            "form": form
        }
    )



def login_view(request):

    if request.user.is_authenticated:

        return redirect(
            "main"
        )


    if request.method == "POST":

        username = request.POST.get(
            "username"
        )

        password = request.POST.get(
            "password"
        )


        user = authenticate(
            request,
            username=username,
            password=password
        )


        if user is not None:

            login(
                request,
                user
            )

            return redirect(
                "main"
            )


        messages.error(
            request,
            "아이디 또는 비밀번호가 올바르지 않습니다."
        )


    return render(
        request,
        "market/login.html"
    )


def logout_view(request):

    if request.method == "POST":

        logout(request)

    return redirect(
        "main"
    )


def product_list(request):
    from django.core.paginator import Paginator
    settle_due_auctions()
    products = Product.objects.select_related("seller").prefetch_related("wishlists", "chat_rooms")
    query = request.GET.get("q", "").strip()
    region = request.GET.get("region", "").strip()
    category = request.GET.get("category", "")
    mode = request.GET.get("mode", "")
    sale_type = request.GET.get("type", "")
    if sale_type in ("auction", "normal"):
        products = products.filter(sale_type=sale_type)
    if query:
        products = products.filter(Q(title__icontains=query) | Q(content__icontains=query))
    if region:
        products = products.filter(region__icontains=region)
    if category:
        products = products.filter(category=category)
    if mode in ("wished", "mine", "bids"):
        if not request.user.is_authenticated:
            return redirect("login")
        if mode == "wished":
            products = products.filter(wishlists__user=request.user)
        elif mode == "mine":
            products = products.filter(seller=request.user)
        else:
            products = products.filter(bids__bidder=request.user).distinct()
    if request.GET.get("available"):
        products = products.exclude(status="sold")
    if request.GET.get("sort") == "price":
        products = products.order_by("price", "-created_at")
    elif request.GET.get("sort") == "ending":
        # 진행 중인 경매를 마감 임박 순으로, 나머지는 뒤로
        products = products.filter(sale_type="auction", auction_settled=False).order_by("ends_at")
    page = Paginator(products, 12).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "market/product_list.html", {
        "products": page, "query": query, "region": region,
        "categories": Product.CATEGORY_CHOICES, "selected_category": category,
        "mode": mode, "pagination_query": params.urlencode(), "sale_type": sale_type,
    })


@login_required
def product_create(request):

    if request.method == "POST":

        form = ProductForm(
            request.POST,
            request.FILES
        )

        if form.is_valid():

            product = form.save(
                commit=False
            )

            product.seller = request.user

            image = form.cleaned_data.get(
                "image"
            )

            if image:

                try:
                    product.image_url = upload_product_image(image, request.user.id)
                except ImageUploadError as error:
                    form.add_error("image", str(error))

            if not form.errors:
                product.save()
                return redirect("product_detail", product_id=product.id)

    else:

        form = ProductForm()

    return render(
        request,
        "market/product_form.html",
        {
            "form": form,
            "page_title": "중고상품 등록",
        }
    )


def product_detail(request, product_id):

    product = get_object_or_404(
        Product,
        id=product_id
    )

    if product.is_auction:
        product = settle_auction(product.id)

    Product.objects.filter(
        id=product.id
    ).update(
        view_count=F("view_count") + 1
    )

    product.refresh_from_db(
        fields=["view_count"]
    )

    is_wished = False

    if request.user.is_authenticated:

        is_wished = (
            Wishlist.objects.filter(
                user=request.user,
                product=product
            ).exists()
        )

    context = {
        "product": product,
        "is_wished": is_wished,
    }

    if product.is_auction:
        state = snapshot(product)
        top_id = state["top_bidder_id"]
        context.update({
            "auction": state,
            "unit5": product.bid_unit * 5,
            "is_top_bidder": request.user.is_authenticated and top_id == request.user.id,
            "is_winner": request.user.is_authenticated and product.winner_id == request.user.id,
            "auction_room": (
                ChatRoom.objects.filter(product=product).filter(Q(seller=request.user) | Q(buyer=request.user)).first()
                if request.user.is_authenticated and product.auction_settled and product.winner_id else None
            ),
        })

    return render(
        request,
        "market/product_detail.html",
        context
    )


@login_required
def product_update(request, product_id):

    product = get_object_or_404(
        Product,
        id=product_id
    )

    if product.seller != request.user:
        raise PermissionDenied

    if request.method == "POST":

        form = ProductForm(
            request.POST,
            request.FILES,
            instance=product
        )

        if form.is_valid():

            product = form.save(
                commit=False
            )

            image = form.cleaned_data.get(
                "image"
            )

            if image:

                try:
                    product.image_url = upload_product_image(image, request.user.id)
                except ImageUploadError as error:
                    form.add_error("image", str(error))

            if not form.errors:
                product.save()
                return redirect("product_detail", product_id=product.id)

    else:

        form = ProductForm(
            instance=product
        )

    return render(
        request,
        "market/product_form.html",
        {
            "form": form,
            "page_title": "상품 수정",
        }
    )


@login_required
def product_delete(request, product_id):

    product = get_object_or_404(
        Product,
        id=product_id
    )

    if product.seller != request.user:
        raise PermissionDenied

    if product.is_auction and not product.auction_settled and product.bids.exists():
        messages.error(request, "입찰이 들어온 경매는 마감 전에 삭제할 수 없어요.")
        return redirect("product_detail", product_id=product.id)

    if request.method == "POST":

        product.delete()

        return redirect(
            "product_list"
        )

    return render(
        request,
        "market/product_delete.html",
        {
            "product": product
        }
    )


@login_required
def wishlist_toggle(request, product_id):

    product = get_object_or_404(
        Product,
        id=product_id
    )

    if product.seller == request.user:

        return redirect(
            "product_detail",
            product_id=product.id
        )

    if request.method == "POST":

        wishlist, created = (
            Wishlist.objects
            .get_or_create(
                user=request.user,
                product=product
            )
        )

        if not created:
            wishlist.delete()

    return redirect(
        "product_detail",
        product_id=product.id
    )


@login_required
@require_POST
def chat_start(request, product_id):

    product = get_object_or_404(
        Product,
        id=product_id
    )

    if product.seller == request.user:

        return redirect(
            "product_detail",
            product_id=product.id
        )

    if product.is_auction:
        product = settle_auction(product.id)
        if product.winner_id != request.user.id:
            messages.info(request, "경매 상품은 낙찰된 사람만 판매자와 채팅할 수 있어요.")
            return redirect("product_detail", product_id=product.id)

    room, created = (
        ChatRoom.objects
        .get_or_create(
            product=product,
            buyer=request.user,
            defaults={
                "seller": product.seller
            }
        )
    )

    return redirect(
        "chat_room",
        room_id=room.id
    )


@login_required
def chat_list(request):

    settle_due_auctions()

    rooms = (
        ChatRoom.objects
        .filter(
            Q(seller=request.user)
            |
            Q(buyer=request.user)
        )
        .select_related(
            "product",
            "seller",
            "buyer"
        )
        .order_by("-created_at")
    )

    return render(
        request,
        "market/chat_list.html",
        {
            "rooms": rooms
        }
    )


@login_required
def chat_room(request, room_id):

    room = get_object_or_404(
        ChatRoom.objects.select_related(
            "product",
            "seller",
            "buyer"
        ),
        id=room_id
    )

    if (
        request.user != room.seller
        and
        request.user != room.buyer
    ):
        raise PermissionDenied

    chat_messages = (
        room.messages
        .select_related("sender")
        .all()
    )

    return render(
        request,
        "market/chat_room.html",
        {
            "room": room,
            "chat_messages": chat_messages,
        }
    )




@login_required
@require_POST
def product_status(request, product_id):
    product = get_object_or_404(Product, pk=product_id, seller=request.user)
    if product.is_auction_open:
        messages.error(request, "진행 중인 경매는 마감된 뒤에 거래 상태를 바꿀 수 있어요.")
        return redirect("product_detail", product_id=product.id)
    status = request.POST.get("status")
    if status not in dict(Product._meta.get_field("status").choices):
        from django.http import HttpResponseBadRequest
        return HttpResponseBadRequest("올바르지 않은 거래 상태입니다.")
    product.status = status
    product.save(update_fields=["status"])
    return redirect("product_detail", product_id=product.id)


@login_required
@require_POST
def auction_bid(request, product_id):
    """입찰 요청. fetch(JSON)와 일반 폼 제출을 모두 처리한다."""
    get_object_or_404(Product, pk=product_id, sale_type="auction")
    wants_json = request.headers.get("Accept", "").startswith("application/json")

    try:
        amount = int(request.POST.get("amount", ""))
        bid, extended = place_bid(product_id, request.user, amount)
        message = f"{bid.amount:,}원에 입찰했어요! 지금 내가 최고가예요."
        if extended:
            message += " 마감 직전 입찰이라 마감이 1분 연장됐어요."
        ok, status = True, 200
    except ValueError:
        message, ok, status = "입찰 금액을 숫자로 입력해 주세요.", False, 400
    except BidError as error:
        message, ok, status = str(error), False, 400

    if wants_json:
        return JsonResponse({"ok": ok, "message": message}, status=status)
    (messages.success if ok else messages.error)(request, message)
    return redirect("product_detail", product_id=product_id)


def auction_state(request, product_id):
    """경매 현재 상태(JSON). 웹소켓이 닿지 않는 경우를 위해 화면이 주기적으로 확인한다."""
    get_object_or_404(Product, pk=product_id, sale_type="auction")
    product = settle_auction(product_id)
    return JsonResponse(snapshot(product))
