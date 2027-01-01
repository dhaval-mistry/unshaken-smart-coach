"""Bounded cursor format for saved template list pages."""

import base64
import binascii
import json
from uuid import UUID


TEMPLATE_NAME_MAX_LENGTH = 150
POSITION_MAX = 2_147_483_647  # Largest value a PostgreSQL integer column holds.
# JSON may use six bytes for each control character. The position, UUID, quotes,
# commas, and brackets add 54 bytes. Base64 rounds each three bytes up to four.
TEMPLATE_CURSOR_MAX_LENGTH = 4 * ((6 * TEMPLATE_NAME_MAX_LENGTH + 54 + 2) // 3)


def encode_template_cursor(position, name, identifier):
    """Encode the last emitted position, name and UUID."""
    payload = json.dumps([position, name, str(identifier)], ensure_ascii=False, separators=(',', ':')).encode()
    return base64.urlsafe_b64encode(payload).decode().rstrip('=')


def decode_template_cursor(value):
    """Validate the bounded, canonical template keyset cursor."""
    try:
        if not 1 <= len(value) <= TEMPLATE_CURSOR_MAX_LENGTH:
            raise ValueError()
        payload = base64.b64decode(value + '=' * (-len(value) % 4), altchars=b'-_', validate=True)
        position, name, identifier = json.loads(payload.decode())
        if type(position) is not int or not 0 <= position <= POSITION_MAX:
            raise ValueError()
        if not isinstance(name, str) or not 1 <= len(name) <= TEMPLATE_NAME_MAX_LENGTH or '\x00' in name:
            raise ValueError()
        identifier = UUID(identifier)
        if encode_template_cursor(position, name, identifier) != value:
            raise ValueError()
        return position, name, identifier
    except (ValueError, TypeError, AttributeError, UnicodeError, binascii.Error, RecursionError):
        raise ValueError('Invalid template cursor') from None
