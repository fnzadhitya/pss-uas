from django.contrib.auth import authenticate
from ninja import Router
from ninja.errors import HttpError

from core.auth import create_access_token, staff_auth
from core.schemas import (
    ErrorResponseSchema,
    LoginInSchema,
    LoginOutSchema,
    UserOutSchema,
)

router = Router(tags=["Auth"])


@router.post(
    "/login",
    response={200: LoginOutSchema, 401: ErrorResponseSchema},
    summary="Login pengguna",
    description="Autentikasi menggunakan username & password, mengembalikan JWT access token dan detail user.",
)
def login(request, payload: LoginInSchema):
    user = authenticate(
        request,
        username=payload.username,
        password=payload.password,
    )
    if user is None or not user.is_active:
        raise HttpError(401, "Username atau password salah.")

    token = create_access_token(user)
    return 200, LoginOutSchema(
        access_token=token,
        token_type="bearer",
        user=UserOutSchema.from_orm(user),
    )


@router.get(
    "/me",
    auth=staff_auth,
    response={200: UserOutSchema, 401: ErrorResponseSchema, 403: ErrorResponseSchema},
    summary="Profil pengguna login",
    description="Mengambil detail profil user yang sedang login berdasarkan JWT Bearer Token.",
)
def me(request):
    return request.auth
