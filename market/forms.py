from datetime import timedelta

from django import forms
from django.utils import timezone
from django.db import transaction
from django.contrib.auth.models import User
from django.contrib.auth.forms import UserCreationForm

from .models import Profile

from .models import Product

class SignUpForm(UserCreationForm):

    name = forms.CharField(
        max_length=100,
        label="이름"
    )

    birth_date = forms.DateField(
        label="생년월일",
        widget=forms.DateInput(
            attrs={
                "type": "date"
            }
        )
    )

    phone = forms.CharField(
        max_length=20,
        label="휴대폰번호"
    )

    class Meta:

        model = User

        fields = [
            "username",
            "name",
            "birth_date",
            "phone",
            "password1",
            "password2",
        ]


    def clean_username(self):

        username = self.cleaned_data.get(
            "username"
        )

        if User.objects.filter(
            username=username
        ).exists():

            raise forms.ValidationError(
                "이미 사용 중인 아이디입니다."
            )

        return username


    def clean_phone(self):

        phone = self.cleaned_data.get(
            "phone"
        )

        if Profile.objects.filter(
            phone=phone
        ).exists():

            raise forms.ValidationError(
                "이미 사용 중인 휴대폰번호입니다."
            )

        return phone


    @transaction.atomic
    def save(self, commit=True):

        user = super().save(
            commit=False
        )

        user.first_name = self.cleaned_data[
            "name"
        ]

        if commit:

            user.save()

            Profile.objects.create(
                user=user,
                birth_date=self.cleaned_data[
                    "birth_date"
                ],
                phone=self.cleaned_data[
                    "phone"
                ]
            )

        return user

BID_UNIT_CHOICES = [(500, "500원"), (1000, "1,000원"), (5000, "5,000원"), (10000, "10,000원")]
DURATIONS = {
    "3m": timedelta(minutes=3),  # 시연용
    "1d": timedelta(days=1),
    "3d": timedelta(days=3),
    "7d": timedelta(days=7),
}
DURATION_CHOICES = [("3m", "3분 (시연용)"), ("1d", "1일"), ("3d", "3일"), ("7d", "7일")]
AUCTION_FIELDS = ("sale_type", "price", "bid_unit", "duration")


class ProductForm(forms.ModelForm):

    image = forms.ImageField(
        required=False,
        label="상품 사진"
    )

    sale_type = forms.ChoiceField(
        choices=Product.SALE_CHOICES,
        required=False,
        initial="normal",
        label="판매 방식",
    )

    bid_unit = forms.TypedChoiceField(
        choices=BID_UNIT_CHOICES,
        coerce=int,
        required=False,
        initial=1000,
        label="입찰 단위",
    )

    duration = forms.ChoiceField(
        choices=DURATION_CHOICES,
        required=False,
        initial="1d",
        label="경매 기간",
    )

    field_order = [
        "title", "content", "region", "category", "sale_type",
        "price", "bid_unit", "duration", "negotiable", "image",
    ]

    class Meta:
        model = Product

        fields = [
            "title",
            "content",
            "region",
            "price",
            "negotiable",
            "category",
            "sale_type",
            "bid_unit",
            "image",
        ]

        labels = {
            "title": "제목",
            "content": "본문내용",
            "region": "판매 지역",
            "price": "판매 가격 (경매는 시작가)",
            "negotiable": "네고 가능",
            "category": "카테고리",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        product = self.instance
        # 입찰이 들어왔거나 끝난 경매는 가격·방식·기간을 바꿀 수 없다.
        if product.pk and product.is_auction and (product.auction_settled or product.bids.exists()):
            for name in AUCTION_FIELDS:
                self.fields[name].disabled = True
            self.fields["sale_type"].help_text = "입찰이 시작된 경매는 가격과 기간을 바꿀 수 없어요."

    def clean_sale_type(self):
        return self.cleaned_data.get("sale_type") or "normal"

    def clean_bid_unit(self):
        return self.cleaned_data.get("bid_unit") or 1000

    def clean(self):
        data = super().clean()
        if data.get("sale_type") == "auction":
            price = data.get("price")
            if price is not None and price < 1000:
                self.add_error("price", "경매 시작가는 1,000원 이상이어야 해요.")
            if not self.fields["duration"].disabled and not data.get("duration"):
                self.add_error("duration", "경매 기간을 선택해 주세요.")
        return data

    def save(self, commit=True):
        product = super().save(commit=False)
        if product.sale_type == "auction":
            product.negotiable = False
            if not self.fields["duration"].disabled:
                product.ends_at = timezone.now() + DURATIONS[self.cleaned_data["duration"]]
        else:
            product.ends_at = None
        if commit:
            product.save()
        return product

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if image and image.size > 5 * 1024 * 1024:
            raise forms.ValidationError("사진은 5MB 이하로 올려주세요.")
        return image
