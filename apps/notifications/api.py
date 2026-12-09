from uuid import UUID

from ninja import Router

from apps.core.auth import jwt_auth
from apps.core.pagination import paginate
from apps.core.types import AuthenticatedRequest
from apps.notifications.schemas import (
    NotificationPreferenceSchema,
    NotificationPreferenceUpdateSchema,
    NotificationSchema,
)
from apps.notifications.serializers import (
    serialize_notification,
    serialize_preferences,
)
from apps.notifications.services import NotificationService
from config.schema import ApiResponse

router = Router(tags=["Notifications"])


@router.get("", response=ApiResponse[list[NotificationSchema]], auth=jwt_auth)
def list_notifications(request: AuthenticatedRequest, unread_only: bool = False):
    queryset = NotificationService.list_notifications(
        request.auth, unread_only=unread_only
    )
    items, meta = paginate(request, queryset)
    return {
        "message": "Notifications fetched",
        "data": [serialize_notification(notification) for notification in items],
        "meta": meta,
    }


@router.post("/{notification_id}/read", response=ApiResponse[NotificationSchema], auth=jwt_auth)
def mark_notification_read(request: AuthenticatedRequest, notification_id: UUID):
    notification = NotificationService.mark_read(request.auth, notification_id)
    return {
        "message": "Notification marked as read",
        "data": serialize_notification(notification),
    }


@router.post("/read-all", response=ApiResponse[dict], auth=jwt_auth)
def mark_all_read(request: AuthenticatedRequest):
    count = NotificationService.mark_all_read(request.auth)
    return {"message": "Notifications marked as read", "data": {"count": count}}


@router.get(
    "/preferences",
    response=ApiResponse[NotificationPreferenceSchema],
    auth=jwt_auth,
)
def get_preferences(request: AuthenticatedRequest):
    preferences = NotificationService.get_preferences(request.auth)
    return {
        "message": "Notification preferences fetched",
        "data": serialize_preferences(preferences),
    }


@router.patch(
    "/preferences",
    response=ApiResponse[NotificationPreferenceSchema],
    auth=jwt_auth,
)
def update_preferences(
    request: AuthenticatedRequest, payload: NotificationPreferenceUpdateSchema
):
    preferences = NotificationService.update_preferences(
        request.auth, **payload.model_dump(exclude_none=True)
    )
    return {
        "message": "Notification preferences updated",
        "data": serialize_preferences(preferences),
    }
