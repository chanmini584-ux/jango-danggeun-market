from datetime import timedelta

from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone
from market.models import Bid, ChatMessage, ChatRoom, Product, Wishlist

PHOTO = "/static/market/products/photos/{}.jpg"

# (username, 표시 이름) — 샘플 판매자는 로그인할 수 없다.
NEIGHBORS = [
    ("sample_minji", "김민지"), ("sample_junho", "박준호"), ("sample_seoyeon", "이서연"),
    ("sample_doyun", "최도윤"), ("sample_haeun", "정하은"), ("sample_jihoon", "강지훈"),
]

# 일반 판매: (제목, 가격, 카테고리, 사진, 동네, 판매자, 설명, 몇 시간 전, 상태)
MORE_NORMAL = [
    ("필름 카메라 + 가죽 케이스", 95000, "디지털기기", "camera", "역삼동", "sample_minji", "아버지께 물려받은 필름 카메라예요. 셔터와 조리개 모두 정상 작동하고 가죽 케이스가 함께 있어요.", 2, "selling"),
    ("블루투스 헤드셋 박스 풀구성", 42000, "디지털기기", "headphones", "서초동", "sample_junho", "6개월 사용했고 배터리 상태 좋아요. 박스와 충전 케이블 모두 있어요.", 5, "selling"),
    ("이케아 스탠드 조명 화이트", 9000, "가구/인테리어", "lamp", "반포동", "sample_seoyeon", "이사하면서 정리해요. 전구 포함이고 작동 확인했어요.", 7, "selling"),
    ("핸드밀 원두 그라인더", 22000, "생활/주방", "coffee", "방배동", "sample_haeun", "집에서 드립커피 내릴 때 쓰던 핸드밀이에요. 분쇄도 조절 잘 돼요.", 9, "selling"),
    ("접이식 자전거 20인치", 130000, "스포츠/레저", "bicycle", "양재동", "sample_jihoon", "출퇴근용으로 탔어요. 체인과 타이어는 올해 교체했어요.", 12, "reserved"),
    ("전공 서적 컴퓨터구조 외 2권", 15000, "도서", "books", "서초동", "sample_doyun", "필기 거의 없고 깨끗해요. 세 권 같이 가져가실 분께 드려요.", 14, "selling"),
    ("몬스테라 화분 중형", 12000, "기타", "plant", "잠원동", "sample_minji", "새 잎이 계속 나오는 건강한 몬스테라예요. 화분 포함이에요.", 20, "selling"),
    ("여행용 미니 백팩", 18000, "의류/잡화", "bag", "논현동", "sample_junho", "가볍고 수납 많아서 여행 갈 때 좋아요. 지퍼 잘 작동해요.", 26, "selling"),
    ("러닝화 270 거의 새것", 35000, "의류/잡화", "shoes", "역삼동", "sample_seoyeon", "두 번 신고 사이즈가 안 맞아 내놓아요. 밑창 깨끗해요.", 30, "selling"),
    ("27인치 QHD 모니터", 140000, "디지털기기", "monitor", "반포동", "sample_haeun", "듀얼 모니터로 쓰던 제품이에요. 불량 화소 없고 스탠드 높이 조절돼요.", 33, "selling"),
    ("1인용 책상 + 서랍장 세트", 70000, "가구/인테리어", "desk", "서초동", "sample_jihoon", "자취방에 딱 맞는 크기예요. 직접 가져가셔야 해요.", 40, "selling"),
    ("원목 식탁 의자 2개", 38000, "가구/인테리어", "chair", "방배동", "sample_doyun", "두 개 세트예요. 다리 흔들림 없고 상태 좋아요.", 44, "sold"),
    ("읽던 소설책 열 권 나눔", 0, "도서", "books", "서초동", "sample_minji", "이사 전에 정리해요. 가져가실 분 편하게 채팅 주세요.", 50, "selling"),
    ("작은 화분 나눔", 0, "기타", "plant", "반포동", "sample_haeun", "번식해서 늘어난 화분이에요. 작은 화분 두 개 드려요.", 55, "selling"),
    ("무선 이어폰 케이스 포함", 28000, "디지털기기", "headphones", "논현동", "sample_junho", "한쪽 유닛 교체받은 제품이라 저렴하게 올려요. 소리 문제없어요.", 60, "selling"),
    ("미러리스 카메라 삼각대 세트", 25000, "디지털기기", "camera", "양재동", "sample_jihoon", "여행용 삼각대와 리모컨 포함이에요.", 70, "selling"),
    ("미니멀 데스크 램프", 14000, "가구/인테리어", "lamp", "잠원동", "sample_seoyeon", "밝기 3단 조절이 되고 USB 충전식이에요.", 76, "selling"),
    ("자전거 헬멧 + 장갑", 16000, "스포츠/레저", "bicycle", "서초동", "sample_doyun", "한 시즌 썼어요. 헬멧 사이즈 조절 가능해요.", 82, "selling"),
    ("캔버스 에코백 새상품", 8000, "의류/잡화", "bag", "방배동", "sample_haeun", "선물 받았는데 쓰지 않아서 내놓아요.", 90, "selling"),
    ("사무용 일체형 PC", 110000, "디지털기기", "monitor", "역삼동", "sample_minji", "문서 작업용으로 잘 쓰던 PC예요. 윈도우 정품 설치돼 있어요.", 100, "selling"),
]

# 경매: (제목, 시작가, 입찰단위, 카테고리, 사진, 동네, 판매자, 설명, 남은 시간(분), [(입찰자, 금액)...])
AUCTIONS = [
    ("캐논 EOS 미러리스 카메라 렌즈 포함", 150000, 5000, "디지털기기", "camera", "서초동", "sample_minji", "1년 사용했고 셔터 수 3천 컷 이하예요. 렌즈, 충전기, 가방 모두 포함이에요. 직거래 우선이에요.", 313, [("sample_junho", 150000), ("sample_seoyeon", 155000), ("sample_doyun", 165000), ("sample_junho", 170000)]),
    ("노이즈캔슬링 헤드폰 경매", 60000, 5000, "디지털기기", "headphones", "역삼동", "sample_jihoon", "박스와 케이스 모두 있어요. 이어패드는 새것으로 교체했어요.", 160, [("sample_haeun", 60000), ("sample_minji", 65000), ("sample_haeun", 75000)]),
    ("접이식 자전거 경매", 50000, 5000, "스포츠/레저", "bicycle", "양재동", "sample_haeun", "접어서 트렁크에 들어가요. 기어 변속 정상이에요.", 1800, [("sample_doyun", 50000), ("sample_jihoon", 55000)]),
    ("원목 책상 1200mm 이사 정리", 25000, 1000, "가구/인테리어", "desk", "반포동", "sample_doyun", "스크래치 약간 있고 서랍은 잘 열려요. 직접 가져가셔야 해요.", 3000, [("sample_seoyeon", 25000)]),
    ("전공 서적 4권 세트", 8000, 500, "도서", "books", "서초동", "sample_seoyeon", "필기 거의 없는 새 책 수준이에요. 학교 앞에서 거래할 수 있어요.", 38, [("sample_junho", 8000), ("sample_minji", 8500), ("sample_junho", 9500)]),
    ("업무용 일체형 데스크톱", 70000, 5000, "디지털기기", "monitor", "방배동", "sample_junho", "SSD 교체했고 부팅 빨라요. 마우스 키보드 포함이에요.", 5760, []),
    ("빈티지 스탠드 조명", 12000, 1000, "가구/인테리어", "lamp", "서초동", "sample_neighbor", "분위기 좋은 빈티지 조명이에요. 스위치 작동 확인했어요.", 660, [("sample_haeun", 12000), ("sample_doyun", 14000)]),
]


class Command(BaseCommand):
    help = "Add sample listings once. Sample sellers cannot log in."

    def add_arguments(self, parser):
        parser.add_argument("--refresh-auctions", action="store_true",
                            help="샘플 판매자의 경매만 지우고 마감 시각을 새로 잡아 다시 만든다.")
        parser.add_argument("--demo-auction", action="store_true",
                            help="3분 뒤 마감되는 시연용 경매를 하나 더 만든다.")

    @transaction.atomic
    def handle(self, *args, **options):
        seller, created = User.objects.get_or_create(username="sample_neighbor", defaults={"first_name": "동네이웃"})
        if created:
            seller.set_unusable_password()
            seller.save()
        legacy_titles = {
            "데일리 캔버스 토트백": "데일리 백팩 상태 좋아요",
            "홈카페 에스프레소 머신": "홈카페 원두 미개봉",
            "원목 라운지 의자, 상태 좋아요": "패브릭 원목 의자, 상태 좋아요",
            "27인치 모니터 판매합니다": "일체형 데스크톱 판매합니다",
        }
        for old_title, new_title in legacy_titles.items():
            Product.objects.filter(seller=seller, title=old_title, image_url__startswith="/static/market/products/").update(title=new_title)
        rows = [
            ("패브릭 원목 의자, 상태 좋아요", 45000, "가구/인테리어", "chair", "서초동"),
            ("여행용 미러리스 카메라", 220000, "디지털기기", "camera", "반포동"),
            ("따뜻한 빛의 스탠드 조명", 18000, "가구/인테리어", "lamp", "서초동"),
            ("노이즈 캔슬링 무선 헤드폰", 85000, "디지털기기", "headphones", "역삼동"),
            ("주말 산책용 자전거", 110000, "스포츠/레저", "bicycle", "서초동"),
            ("주말에 읽기 좋은 책 세 권", 12000, "도서", "books", "방배동"),
            ("홈카페 원두 미개봉", 65000, "생활가전", "coffee", "반포동"),
            ("잘 자라는 초록 식물 나눔", 0, "기타", "plant", "서초동"),
            ("데일리 백팩 상태 좋아요", 15000, "의류/잡화", "bag", "역삼동"),
            ("일체형 데스크톱 판매합니다", 90000, "디지털기기", "monitor", "방배동"),
            ("거의 새 운동화 250", 28000, "의류/잡화", "shoes", "서초동"),
            ("작업용 원목 책상", 55000, "가구/인테리어", "desk", "반포동"),
        ]
        count = 0
        for index, (title, price, category, image, region) in enumerate(rows):
            product, made = Product.objects.get_or_create(seller=seller, title=title, defaults={
                "price": price, "category": category, "region": "서울 " + region,
                "image_url": f"/static/market/products/photos/{image}.jpg",
                "content": "과제 시연용 샘플 상품입니다.\n\n아껴 사용한 물건을 필요한 이웃에게 전하고 싶어요. 사용감은 조금 있지만 상태는 좋습니다. 가까운 곳에서 직거래를 희망해요. 편하게 채팅 주세요!",
                "negotiable": True, "status": "reserved" if index == 4 else "selling"})
            if not made and product.image_url == f"/static/market/products/{image}.svg":
                product.image_url = f"/static/market/products/photos/{image}.jpg"
                product.save(update_fields=["image_url"])
            count += made
        self.stdout.write(self.style.SUCCESS(f"Created {count} sample listings (existing listings preserved)."))
        self.seed_market(seller, options)

    # ------------------------------------------------------------------
    def neighbor(self, username, first_name):
        user, created = User.objects.get_or_create(username=username, defaults={"first_name": first_name})
        if created:
            user.set_unusable_password()
            user.save()
        return user

    def seed_market(self, base_seller, options):
        now = timezone.now()
        users = {"sample_neighbor": base_seller}
        for username, name in NEIGHBORS:
            users[username] = self.neighbor(username, name)
        sample_users = list(users.values())

        if options["refresh_auctions"]:
            deleted, _ = Product.objects.filter(sale_type="auction", seller__in=sample_users).delete()
            self.stdout.write(f"Removed {deleted} old sample auction rows.")

        # 1) 일반 판매 상품 추가
        made_normal = 0
        for index, (title, price, category, image, region, owner, content, hours, status) in enumerate(MORE_NORMAL):
            product, made = Product.objects.get_or_create(seller=users[owner], title=title, defaults={
                "price": price, "category": category, "region": "서울 " + region, "content": content,
                "image_url": PHOTO.format(image), "negotiable": price > 0 and index % 3 != 0, "status": status})
            if made:
                made_normal += 1
                Product.objects.filter(pk=product.pk).update(
                    created_at=now - timedelta(hours=hours, minutes=index * 7), view_count=12 + (index * 17) % 90)
                for k, buyer in enumerate(u for u in sample_users if u != product.seller):
                    if (index + k) % 4 == 0:
                        Wishlist.objects.get_or_create(user=buyer, product=product)
                if index % 3 == 0:
                    buyer = next(u for u in sample_users if u != product.seller)
                    room, _ = ChatRoom.objects.get_or_create(product=product, buyer=buyer, defaults={"seller": product.seller})
                    if not room.messages.exists():
                        ChatMessage.objects.create(room=room, sender=buyer, content="안녕하세요, 아직 판매 중이세요?")
                        ChatMessage.objects.create(room=room, sender=product.seller, content="네, 아직 있어요! 편하신 시간에 보러 오세요.")
        self.stdout.write(self.style.SUCCESS(f"Created {made_normal} more normal listings."))

        # 2) 경매 상품 추가
        made_auctions = 0
        for index, (title, start, unit, category, image, region, owner, content, minutes_left, bids) in enumerate(AUCTIONS):
            product, made = Product.objects.get_or_create(seller=users[owner], title=title, defaults={
                "price": start, "category": category, "region": "서울 " + region, "content": content,
                "image_url": PHOTO.format(image), "sale_type": "auction", "bid_unit": unit,
                "ends_at": now + timedelta(minutes=minutes_left)})
            if not made:
                continue
            made_auctions += 1
            Product.objects.filter(pk=product.pk).update(
                created_at=now - timedelta(hours=3 + index * 5), view_count=40 + index * 23)
            for k, (bidder, amount) in enumerate(bids):
                bid = Bid.objects.create(product=product, bidder=users[bidder], amount=amount)
                Bid.objects.filter(pk=bid.pk).update(created_at=now - timedelta(minutes=(len(bids) - k) * 25))
            for buyer in sample_users[: index % 3 + 1]:
                if buyer != product.seller:
                    Wishlist.objects.get_or_create(user=buyer, product=product)
        self.stdout.write(self.style.SUCCESS(f"Created {made_auctions} sample auctions."))

        # 3) 시연용: 3분 뒤 마감
        if options["demo_auction"]:
            stamp = timezone.localtime(now).strftime("%H:%M")
            product = Product.objects.create(
                seller=users["sample_neighbor"], title=f"시연용 경매 ({stamp} 등록, 3분 뒤 마감)", price=10000,
                category="기타", region="서울 서초동", content="마감과 낙찰 흐름을 보여 주는 시연용 경매예요.",
                image_url=PHOTO.format("lamp"), sale_type="auction", bid_unit=1000, ends_at=now + timedelta(minutes=3))
            Bid.objects.create(product=product, bidder=users["sample_minji"], amount=10000)
            self.stdout.write(self.style.SUCCESS(f"Demo auction ready: /products/{product.pk}/"))
