from fastapi import APIRouter, Response

from app.core.dependencies import DB, CurrentUserID, Redis
from app.schemas.user import (
    RegisterDeviceTokenRequest,
    RemoveDeviceTokenRequest,
    UpdateUserRequest,
    UpdateUserResponse,
    UserAddressResponse,
    UserResponse,
)
from app.services.user_service import UserService

router = APIRouter(prefix="/users", tags=["Users"])


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Pobierz profil zalogowanego użytkownika",
)
async def get_me(
    user_id: CurrentUserID,
    db: DB,
) -> UserResponse:
    user_service = UserService(db)
    user = await user_service.get_by_id(user_id)
    data = user_service.to_response_dict(user)

    address = data["address"]
    address_response = (
        UserAddressResponse(
            street=address["street"],
            city=address["city"],
            postal_code=address["postal_code"],
            country=address["country"],
        )
        if address
        else None
    )

    return UserResponse(
        id=data["id"],
        phone_number=data["phone_number"],
        full_name=data["full_name"],
        email=data["email"],
        address=address_response,
        account_type=data["account_type"],
        is_profile_complete=data["is_profile_complete"],
        is_phone_verified=data["is_phone_verified"],
        created_at=data["created_at"],
    )


@router.patch(
    "/me",
    response_model=UpdateUserResponse,
    summary="Zaktualizuj profil użytkownika",
)
async def update_me(
    body: UpdateUserRequest,
    user_id: CurrentUserID,
    db: DB,
) -> UpdateUserResponse:
    """
    Updates user profile. PESEL is write-only — never returned in responses.
    PESEL and address are required before signing a loan agreement.
    """
    user_service = UserService(db)
    user = await user_service.update_profile(user_id, body)
    address = user_service.to_address_dict(user)

    return UpdateUserResponse(
        id=str(user.id),
        full_name=user.full_name,
        email=user.email,
        address=UserAddressResponse(**address) if address else None,
        is_profile_complete=user.is_profile_complete,
    )


@router.post(
    "/me/device-token",
    status_code=200,
    summary="Zarejestruj token FCM dla push notyfikacji",
)
async def register_device_token(
    body: RegisterDeviceTokenRequest,
    user_id: CurrentUserID,
    redis: Redis,
) -> dict:
    """
    Stores FCM token in Redis keyed by user_id.
    Multiple devices per user are supported.
    """
    key = f"fcm:{user_id}"
    # Store as a Redis Set — one user can have multiple devices
    await redis.sadd(key, f"{body.platform}:{body.fcm_token}")
    # No expiry — tokens are managed explicitly
    return {"message": "Token zarejestrowany", "device_id": f"dev_{user_id[:14]}"}


@router.delete(
    "/me/device-token",
    status_code=204,
    summary="Usuń token FCM (np. po wylogowaniu)",
)
async def remove_device_token(
    body: RemoveDeviceTokenRequest,
    user_id: CurrentUserID,
    redis: Redis,
) -> Response:
    """Removes the FCM token for the current device from Redis."""
    key = f"fcm:{user_id}"
    # Try removing both platforms
    for platform in ("android", "ios"):
        await redis.srem(key, f"{platform}:{body.fcm_token}")
    return Response(status_code=204)
