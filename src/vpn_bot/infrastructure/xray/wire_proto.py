"""
Manual protobuf wire encoding for Xray HandlerService.AlterInbound.

Avoids checked-in protoc output; compatible with Xray-core TypedMessage types.
"""

from __future__ import annotations

# Full protobuf message names as used by Xray serial.TypedMessage.
TM_ADD_USER = "xray.app.proxyman.command.AddUserOperation"
TM_REMOVE_USER = "xray.app.proxyman.command.RemoveUserOperation"
TM_VLESS_ACCOUNT = "xray.proxy.vless.Account"


def _varint(n: int) -> bytes:
    out = bytearray()
    while n > 0x7F:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n & 0x7F)
    return bytes(out)


def _encode_string_field(field_number: int, s: str) -> bytes:
    b = s.encode("utf-8")
    tag = (field_number << 3) | 2
    return _varint(tag) + _varint(len(b)) + b


def _encode_bytes_field(field_number: int, data: bytes) -> bytes:
    tag = (field_number << 3) | 2
    return _varint(tag) + _varint(len(data)) + data


def _encode_uint32_field(field_number: int, value: int) -> bytes:
    tag = (field_number << 3) | 0
    return _varint(tag) + _varint(value)


def _encode_message_field(field_number: int, inner: bytes) -> bytes:
    tag = (field_number << 3) | 2
    return _varint(tag) + _varint(len(inner)) + inner


def _typed_message(type_name: str, inner: bytes) -> bytes:
    return _encode_string_field(1, type_name) + _encode_bytes_field(2, inner)


def encode_vless_account(uuid: str, flow: str) -> bytes:
    """xray.proxy.vless.Account"""
    parts = _encode_string_field(1, uuid)
    if flow:
        parts += _encode_string_field(2, flow)
    return parts


def encode_user(level: int, email: str, account_type: str, account_body: bytes) -> bytes:
    """xray.common.protocol.User"""
    acc = _typed_message(account_type, account_body)
    return (
        _encode_uint32_field(1, level)
        + _encode_string_field(2, email)
        + _encode_message_field(3, acc)
    )


def encode_add_user_operation(level: int, email: str, vless_uuid: str, flow: str) -> bytes:
    acc = encode_vless_account(vless_uuid, flow)
    user = encode_user(level, email, TM_VLESS_ACCOUNT, acc)
    return _encode_message_field(1, user)


def encode_remove_user_operation(email: str) -> bytes:
    return _encode_string_field(1, email)


def encode_alter_inbound_add_user(
    inbound_tag: str,
    level: int,
    email: str,
    vless_uuid: str,
    flow: str,
) -> bytes:
    inner = encode_add_user_operation(level, email, vless_uuid, flow)
    op = _typed_message(TM_ADD_USER, inner)
    return _encode_string_field(1, inbound_tag) + _encode_message_field(2, op)


def encode_alter_inbound_remove_user(inbound_tag: str, email: str) -> bytes:
    inner = encode_remove_user_operation(email)
    op = _typed_message(TM_REMOVE_USER, inner)
    return _encode_string_field(1, inbound_tag) + _encode_message_field(2, op)
