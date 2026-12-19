"""Staff authorisation for the media endpoints: the shared gate (staff/permissions.py) with the media
permission. Active staff, a verified second factor when STAFF_REQUIRE_OTP, then society.manage_media."""
from staff.permissions import require_perm

MANAGE_MEDIA = "society.manage_media"
MANAGE_TEAM = "society.manage_team"
MANAGE_CONTENT = "society.manage_content"

require_staff = require_perm(MANAGE_MEDIA)
require_team = require_perm(MANAGE_TEAM)
require_content = require_perm(MANAGE_CONTENT)
