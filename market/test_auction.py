from datetime import timedelta

from asgiref.sync import async_to_sync, sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import AnonymousUser, User
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from .auction import BidError, place_bid, settle_auction, settle_due_auctions
from .models import Bid, ChatRoom, Product
from .routing import websocket_urlpatterns


def make_auction(seller, start=10000, unit=1000, ends_in=timedelta(hours=1), **extra):
    return Product.objects.create(
        seller=seller, title="경매 테스트", content="설명", region="서울 서초동",
        price=start, category="기타", sale_type="auction", bid_unit=unit,
        ends_at=timezone.now() + ends_in, **extra,
    )


class BidRuleTests(TestCase):
    def setUp(self):
        self.seller = User.objects.create_user("seller")
        self.a = User.objects.create_user("bidder_a", first_name="김민지")
        self.b = User.objects.create_user("bidder_b")
        self.auction = make_auction(self.seller)

    def test_first_bid_must_reach_start_price(self):
        with self.assertRaises(BidError):
            place_bid(self.auction.pk, self.a, 9999)
        bid, _ = place_bid(self.auction.pk, self.a, 10000)
        self.assertEqual(bid.amount, 10000)

    def test_next_bid_must_beat_top_by_unit(self):
        place_bid(self.auction.pk, self.a, 10000)
        with self.assertRaises(BidError):
            place_bid(self.auction.pk, self.b, 10500)  # 단위(1000) 미만 상승
        place_bid(self.auction.pk, self.b, 11000)
        self.assertEqual(self.auction.current_price, 11000)
        self.assertEqual(self.auction.min_next_bid, 12000)

    def test_seller_and_current_top_bidder_cannot_bid(self):
        with self.assertRaises(BidError):
            place_bid(self.auction.pk, self.seller, 50000)
        place_bid(self.auction.pk, self.a, 10000)
        with self.assertRaises(BidError):
            place_bid(self.auction.pk, self.a, 20000)

    def test_rejects_closed_normal_and_absurd_bids(self):
        with self.assertRaises(BidError):
            place_bid(self.auction.pk, self.a, 999_999_999)
        closed = make_auction(self.seller, ends_in=timedelta(seconds=-1))
        with self.assertRaises(BidError):
            place_bid(closed.pk, self.a, 20000)
        normal = Product.objects.create(seller=self.seller, title="일반", content="x", region="서울", price=100)
        with self.assertRaises(BidError):
            place_bid(normal.pk, self.a, 1000)
        self.assertEqual(Bid.objects.count(), 0)

    def test_last_minute_bid_extends_deadline(self):
        near = make_auction(self.seller, ends_in=timedelta(seconds=30))
        before = near.ends_at
        _, extended = place_bid(near.pk, self.a, 10000)
        near.refresh_from_db()
        self.assertTrue(extended)
        self.assertEqual(near.ends_at, before + timedelta(seconds=60))
        _, extended = place_bid(self.auction.pk, self.a, 10000)
        self.assertFalse(extended)


class SettlementTests(TestCase):
    def setUp(self):
        self.seller = User.objects.create_user("seller")
        self.a = User.objects.create_user("bidder_a")
        self.b = User.objects.create_user("bidder_b")

    def expire(self, product):
        Product.objects.filter(pk=product.pk).update(ends_at=timezone.now() - timedelta(seconds=1))

    def test_highest_bidder_wins_and_chat_room_opens_once(self):
        product = make_auction(self.seller)
        place_bid(product.pk, self.a, 10000)
        place_bid(product.pk, self.b, 12000)
        self.expire(product)
        settle_auction(product.pk)
        settle_auction(product.pk)  # 두 번 불러도 결과는 같다
        product.refresh_from_db()
        self.assertTrue(product.auction_settled)
        self.assertEqual(product.winner, self.b)
        self.assertEqual(product.status, "reserved")
        self.assertEqual(product.auction_result, "won")
        room = ChatRoom.objects.get()
        self.assertEqual((room.seller, room.buyer, room.product), (self.seller, self.b, product))

    def test_no_bids_means_unsold(self):
        product = make_auction(self.seller)
        self.expire(product)
        settle_auction(product.pk)
        product.refresh_from_db()
        self.assertEqual(product.auction_result, "unsold")
        self.assertIsNone(product.winner)
        self.assertFalse(ChatRoom.objects.exists())

    def test_running_auction_is_not_settled(self):
        product = make_auction(self.seller)
        place_bid(product.pk, self.a, 10000)
        settle_due_auctions()
        product.refresh_from_db()
        self.assertFalse(product.auction_settled)

    def test_settle_due_auctions_handles_all_expired(self):
        products = [make_auction(self.seller) for _ in range(3)]
        for p in products:
            self.expire(p)
        settle_due_auctions()
        self.assertEqual(Product.objects.filter(auction_settled=True).count(), 3)


class AuctionViewTests(TestCase):
    def setUp(self):
        self.seller = User.objects.create_user("seller", password="Valid-pass-123!")
        self.a = User.objects.create_user("bidder_a", password="Valid-pass-123!", first_name="김민지")
        self.b = User.objects.create_user("bidder_b", password="Valid-pass-123!")
        self.auction = make_auction(self.seller)

    def bid(self, user, amount, json=True):
        self.client.force_login(user)
        headers = {"HTTP_ACCEPT": "application/json"} if json else {}
        return self.client.post(reverse("auction_bid", args=[self.auction.pk]), {"amount": amount}, **headers)

    def test_bid_endpoint_json_and_login_required(self):
        self.client.logout()
        self.assertEqual(self.client.post(reverse("auction_bid", args=[self.auction.pk]), {"amount": 10000}).status_code, 302)
        response = self.bid(self.a, 10000)
        self.assertEqual((response.status_code, response.json()["ok"]), (200, True))
        response = self.bid(self.b, 10000)
        self.assertEqual(response.status_code, 400)
        self.assertIn("11,000원 이상", response.json()["message"])
        self.assertEqual(self.bid(self.b, "abc").status_code, 400)
        self.assertEqual(self.client.get(reverse("auction_bid", args=[self.auction.pk])).status_code, 405)

    def test_detail_masks_other_bidders_and_shows_me(self):
        self.bid(self.a, 10000)
        self.client.force_login(self.b)
        html = self.client.get(reverse("product_detail", args=[self.auction.pk])).content.decode()
        self.assertIn("김**", html)
        self.assertNotIn("김민지", html)
        self.client.force_login(self.a)
        response = self.client.get(reverse("product_detail", args=[self.auction.pk]))
        self.assertTrue(response.context["is_top_bidder"])

    def test_auction_chat_only_for_winner_after_close(self):
        self.bid(self.a, 10000)
        start = reverse("chat_start", args=[self.auction.pk])
        self.client.force_login(self.a)
        self.client.post(start)
        self.assertFalse(ChatRoom.objects.exists())  # 마감 전에는 채팅 불가
        Product.objects.filter(pk=self.auction.pk).update(ends_at=timezone.now() - timedelta(seconds=1))
        self.client.force_login(self.b)
        self.client.post(start)
        self.assertEqual(ChatRoom.objects.filter(buyer=self.b).count(), 0)  # 낙찰자가 아니면 불가
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(start).status_code, 302)
        room = ChatRoom.objects.get()
        self.assertEqual(room.buyer, self.a)
        self.assertContains(self.client.get(reverse("chat_room", args=[room.pk])), "경매 낙찰 거래")

    def test_seller_cannot_delete_or_change_status_while_bidding(self):
        self.bid(self.a, 10000)
        self.client.force_login(self.seller)
        self.client.post(reverse("product_delete", args=[self.auction.pk]))
        self.assertTrue(Product.objects.filter(pk=self.auction.pk).exists())
        self.client.post(reverse("product_status", args=[self.auction.pk]), {"status": "sold"})
        self.auction.refresh_from_db()
        self.assertEqual(self.auction.status, "selling")

    def test_list_filters_sorting_and_bid_history(self):
        make_auction(self.seller, ends_in=timedelta(minutes=5))
        Product.objects.create(seller=self.seller, title="일반 상품", content="x", region="서울", price=500)
        self.assertEqual(self.client.get(reverse("main"), {"type": "auction"}).context["products"].paginator.count, 2)
        self.assertEqual(self.client.get(reverse("main"), {"type": "normal"}).context["products"].paginator.count, 1)
        ending = list(self.client.get(reverse("main"), {"sort": "ending"}).context["products"])
        self.assertEqual(ending[0].ends_at < ending[1].ends_at, True)
        self.bid(self.a, 10000)
        self.assertEqual(self.client.get(reverse("main"), {"mode": "bids"}).context["products"].paginator.count, 1)

    def test_create_auction_sets_deadline_and_locks_after_bids(self):
        self.client.force_login(self.seller)
        data = {"title": "새 경매", "content": "설명", "region": "서초동", "price": 20000, "category": "기타",
                "sale_type": "auction", "bid_unit": 5000, "duration": "3m"}
        self.client.post(reverse("product_create"), data)
        product = Product.objects.get(title="새 경매")
        self.assertTrue(product.is_auction_open)
        self.assertEqual(product.bid_unit, 5000)
        self.assertLess(product.ends_at - timezone.now(), timedelta(minutes=3, seconds=1))
        # 시작가 검증
        bad = dict(data, title="싼 경매", price=500)
        response = self.client.post(reverse("product_create"), bad)
        self.assertIn("price", response.context["form"].errors)
        # 입찰 후에는 가격·기간을 바꿀 수 없다
        place_bid(product.pk, self.a, 20000)
        self.client.post(reverse("product_update", args=[product.pk]), dict(data, price=1000, duration="7d", title="제목만 수정"))
        product.refresh_from_db()
        self.assertEqual((product.title, product.price), ("제목만 수정", 20000))


class AuctionRealtimeTests(TransactionTestCase):
    def test_bid_is_pushed_to_viewers_and_non_auction_is_rejected(self):
        seller = User.objects.create_user("rt_seller")
        bidder = User.objects.create_user("rt_bidder", first_name="박지훈")
        auction = make_auction(seller)
        normal = Product.objects.create(seller=seller, title="일반", content="x", region="서울", price=100)

        async def scenario():
            app = URLRouter(websocket_urlpatterns)
            rejected = WebsocketCommunicator(app, f"/ws/auction/{normal.pk}/")
            rejected.scope["user"] = AnonymousUser()
            connected, _ = await rejected.connect()
            self.assertFalse(connected)

            viewer = WebsocketCommunicator(app, f"/ws/auction/{auction.pk}/")
            viewer.scope["user"] = AnonymousUser()  # 로그인하지 않아도 구경은 가능
            connected, _ = await viewer.connect()
            self.assertTrue(connected)
            try:
                await sync_to_async(place_bid)(auction.pk, bidder, 15000)
                payload = await viewer.receive_json_from()
                self.assertEqual(payload["current_price"], 15000)
                self.assertEqual(payload["bid_count"], 1)
                self.assertEqual(payload["min_next_bid"], 16000)
                self.assertEqual(payload["top_bidder_id"], bidder.id)
                self.assertEqual(payload["bids"][0]["name"], "박**")
                await viewer.send_json_to({"amount": 99999})  # 소켓으로는 입찰할 수 없다
                self.assertTrue(await viewer.receive_nothing(timeout=0.1))
                self.assertEqual(await sync_to_async(Bid.objects.count)(), 1)
            finally:
                await viewer.disconnect()

        async_to_sync(scenario)()


class AuctionStateEndpointTests(TestCase):
    def test_state_endpoint_is_public_and_settles_expired_auction(self):
        seller = User.objects.create_user("seller")
        bidder = User.objects.create_user("bidder")
        auction = make_auction(seller)
        place_bid(auction.pk, bidder, 10000)
        data = self.client.get(reverse("auction_state", args=[auction.pk])).json()
        self.assertEqual((data["current_price"], data["bid_count"], data["settled"]), (10000, 1, False))
        Product.objects.filter(pk=auction.pk).update(ends_at=timezone.now() - timedelta(seconds=1))
        self.assertTrue(self.client.get(reverse("auction_state", args=[auction.pk])).json()["settled"])
        self.assertEqual(self.client.get(reverse("auction_state", args=[99999])).status_code, 404)
