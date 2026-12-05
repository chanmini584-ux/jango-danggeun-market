from django.urls import path

from .consumers import ChatConsumer, AuctionConsumer


websocket_urlpatterns = [

    path(
        "ws/chat/<int:room_id>/",
        ChatConsumer.as_asgi()
    ),

    path(
        "ws/auction/<int:product_id>/",
        AuctionConsumer.as_asgi()
    ),

]