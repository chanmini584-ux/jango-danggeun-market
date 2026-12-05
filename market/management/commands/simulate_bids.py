import time

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from market.auction import BidError, place_bid
from market.models import Product


class Command(BaseCommand):
    help = "시연용: 샘플 이웃들이 지정한 경매에 번갈아 입찰한다. 화면의 실시간 갱신을 보여 줄 때 쓴다."

    def add_arguments(self, parser):
        parser.add_argument("product_id", type=int)
        parser.add_argument("--count", type=int, default=5, help="입찰 횟수 (기본 5)")
        parser.add_argument("--interval", type=float, default=6, help="입찰 간격 초 (기본 6)")

    def handle(self, *args, **options):
        try:
            product = Product.objects.get(pk=options["product_id"], sale_type="auction")
        except Product.DoesNotExist:
            raise CommandError("해당 번호의 경매가 없어요.")
        neighbors = list(User.objects.filter(username__startswith="sample_").exclude(pk=product.seller_id))
        if len(neighbors) < 2:
            raise CommandError("샘플 이웃이 없어요. 먼저 `manage.py seed_market`을 실행하세요.")
        for i in range(options["count"]):
            product.refresh_from_db()
            top = product.top_bid
            bidder = next(u for u in neighbors[i % len(neighbors):] + neighbors if not top or u.pk != top.bidder_id)
            amount = product.min_next_bid + product.bid_unit * (i % 2)
            try:
                place_bid(product.pk, bidder, amount)
                self.stdout.write(f"{bidder.first_name or bidder.username} → {amount:,}원")
            except BidError as error:
                self.stdout.write(self.style.WARNING(f"중단: {error}"))
                break
            if i < options["count"] - 1:
                time.sleep(options["interval"])
