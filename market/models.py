from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone


class Profile(models.Model):

    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="profile"
    )

    birth_date = models.DateField(
        verbose_name="생년월일"
    )

    phone = models.CharField(
        max_length=20,
        unique=True,
        verbose_name="휴대폰번호"
    )

    def __str__(self):
        return self.user.username

class Product(models.Model):
    CATEGORY_CHOICES = [(v, v) for v in ["디지털기기", "가구/인테리어", "생활가전", "생활/주방", "의류/잡화", "스포츠/레저", "도서", "기타"]]
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default="기타")
    status = models.CharField(max_length=10, choices=[("selling", "판매중"), ("reserved", "예약중"), ("sold", "거래완료")], default="selling")


    seller = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="products"
    )

    title = models.CharField(
        max_length=100
    )

    content = models.TextField()

    image_url = models.URLField(
        blank=True,
        null=True
    )

    region = models.CharField(
        max_length=100
    )

    price = models.PositiveIntegerField()

    negotiable = models.BooleanField(
        default=False
    )

    view_count = models.PositiveIntegerField(
        default=0
    )

    # --- 경매 ---------------------------------------------------------
    # sale_type이 "auction"이면 price는 경매 시작가로 쓴다.
    SALE_CHOICES = [("normal", "일반 판매"), ("auction", "경매")]
    sale_type = models.CharField(max_length=10, choices=SALE_CHOICES, default="normal")
    bid_unit = models.PositiveIntegerField(default=1000, verbose_name="입찰 단위")
    ends_at = models.DateTimeField(null=True, blank=True, verbose_name="경매 마감 시각")
    auction_settled = models.BooleanField(default=False)
    winner = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="won_products"
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    updated_at = models.DateTimeField(
        auto_now=True
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    @property
    def wish_count(self):
        return self.wishlists.count()

    @property
    def chat_count(self):
        return self.chat_rooms.count()

    # --- 경매 헬퍼 ----------------------------------------------------
    @property
    def is_auction(self):
        return self.sale_type == "auction"

    @property
    def is_auction_open(self):
        return self.is_auction and not self.auction_settled and self.ends_at is not None and timezone.now() < self.ends_at

    @property
    def top_bid(self):
        return self.bids.order_by("-amount", "created_at").first()

    @property
    def current_price(self):
        top = self.top_bid if self.is_auction else None
        return top.amount if top else self.price

    @property
    def min_next_bid(self):
        top = self.top_bid
        return top.amount + self.bid_unit if top else self.price

    @property
    def bid_count(self):
        return self.bids.count()

    @property
    def auction_result(self):
        """종료된 경매의 결과: sold(낙찰) / unsold(유찰) / None(진행 중)."""
        if not self.is_auction or not self.auction_settled:
            return None
        return "won" if self.winner_id else "unsold"


class Wishlist(models.Model):

    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="wishlists"
    )

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="wishlists"
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "product"],
                name="unique_user_product_wishlist"
            )
        ]

    def __str__(self):
        return f"{self.user.username} - {self.product.title}"


class ChatRoom(models.Model):

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="chat_rooms"
    )

    seller = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="selling_chat_rooms"
    )

    buyer = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="buying_chat_rooms"
    )

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["product", "buyer"],
                name="unique_product_buyer_chatroom"
            )
        ]

    def __str__(self):
        return f"{self.product.title} / {self.seller.username} - {self.buyer.username}"


class ChatMessage(models.Model):

    room = models.ForeignKey(
        ChatRoom,
        on_delete=models.CASCADE,
        related_name="messages"
    )

    sender = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="chat_messages"
    )

    content = models.TextField()

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.sender.username}: {self.content[:20]}"


class Bid(models.Model):

    product = models.ForeignKey(
        Product,
        on_delete=models.CASCADE,
        related_name="bids"
    )

    bidder = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="bids"
    )

    amount = models.PositiveIntegerField()

    created_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["-amount", "created_at"]
        indexes = [models.Index(fields=["product", "-amount"])]

    def __str__(self):
        return f"{self.bidder.username} → {self.product.title}: {self.amount}"
