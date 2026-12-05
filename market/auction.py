"""경매 핵심 규칙.

화면(views)과 실시간 전송(consumers)은 이 모듈의 함수만 호출한다.
입찰 규칙은 place_bid, 마감·낙찰 처리는 settle_auction에만 있다.
"""
import logging
from datetime import timedelta

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction
from django.utils import timezone

from .models import Bid, ChatRoom, Product

logger = logging.getLogger(__name__)

MAX_BID = 100_000_000
# 마감 직전(이 시간 이내)에 입찰하면 마감이 같은 만큼 연장된다. 막판 가로채기 방지.
SNIPE_WINDOW = timedelta(seconds=60)


class BidError(Exception):
    """사용자에게 그대로 보여줘도 되는 입찰 거절 사유."""


def group_name(product_id):
    return f"auction-{product_id}"


@transaction.atomic
def place_bid(product_id, user, amount):
    """입찰 한 건을 검증하고 저장한다. 성공하면 (Bid, 마감연장여부)를 돌려준다.

    select_for_update로 상품 행을 잠가, 두 사람이 동시에 같은 금액을
    입찰해도 한 명만 통과하게 한다. (SQLite는 쓰기 자체가 순차 처리된다.)
    """
    product = Product.objects.select_for_update().get(pk=product_id)
    now = timezone.now()

    if not product.is_auction:
        raise BidError("경매 상품이 아니에요.")
    if product.auction_settled or now >= product.ends_at:
        raise BidError("이미 마감된 경매예요.")
    if product.seller_id == user.id:
        raise BidError("내 경매에는 입찰할 수 없어요.")

    top = product.top_bid
    if top and top.bidder_id == user.id:
        raise BidError("이미 내가 최고가 입찰자예요.")

    minimum = top.amount + product.bid_unit if top else product.price
    if amount < minimum:
        raise BidError(f"{minimum:,}원 이상으로 입찰해 주세요.")
    if amount > MAX_BID:
        raise BidError("입찰 금액이 너무 커요.")

    bid = Bid.objects.create(product=product, bidder=user, amount=amount)

    extended = product.ends_at - now <= SNIPE_WINDOW
    if extended:
        product.ends_at = product.ends_at + SNIPE_WINDOW
        product.save(update_fields=["ends_at"])

    transaction.on_commit(lambda: broadcast(product.pk))
    return bid, extended


def settle_auction(product_id):
    """마감 시각이 지난 경매를 한 번만 낙찰/유찰 처리한다. 여러 번 불러도 안전하다."""
    with transaction.atomic():
        product = Product.objects.select_for_update().get(pk=product_id)
        if not product.is_auction or product.auction_settled or product.ends_at > timezone.now():
            return product
        top = product.top_bid
        product.auction_settled = True
        if top:
            product.winner = top.bidder
            product.status = "reserved"
            ChatRoom.objects.get_or_create(
                product=product, buyer=top.bidder, defaults={"seller": product.seller}
            )
        product.save()
        transaction.on_commit(lambda: broadcast(product.pk))
    return product


def settle_due_auctions():
    """마감이 지났지만 아직 처리되지 않은 경매를 모두 처리한다."""
    due = Product.objects.filter(
        sale_type="auction", auction_settled=False, ends_at__lte=timezone.now()
    ).values_list("pk", flat=True)
    for pk in list(due):
        settle_auction(pk)


def mask_name(user):
    """다른 입찰자에게는 이름 첫 글자만 보여준다. 예: 김민지 → 김**"""
    name = user.first_name or user.username
    return name[0] + "**"


def snapshot(product):
    """화면(웹소켓)에 보낼 경매 현재 상태."""
    top = product.top_bid
    recent = product.bids.select_related("bidder").order_by("-created_at")[:10]
    return {
        "current_price": product.current_price,
        "bid_count": product.bid_count,
        "min_next_bid": product.min_next_bid,
        "ends_at": product.ends_at.isoformat() if product.ends_at else None,
        "settled": product.auction_settled,
        "top_bidder_id": top.bidder_id if top else None,
        "bids": [
            {
                "bidder_id": b.bidder_id,
                "name": mask_name(b.bidder),
                "amount": b.amount,
                "time": timezone.localtime(b.created_at).strftime("%H:%M:%S"),
            }
            for b in recent
        ],
    }


def broadcast(product_id):
    """같은 경매를 보고 있는 모든 접속자에게 현재 상태를 보낸다."""
    try:
        product = Product.objects.get(pk=product_id)
        async_to_sync(get_channel_layer().group_send)(
            group_name(product_id), {"type": "auction.update", "payload": snapshot(product)}
        )
    except Exception:  # 실시간 전송 실패가 입찰 자체를 막으면 안 된다.
        logger.exception("auction broadcast failed for product %s", product_id)
