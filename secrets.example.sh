# Copy this file to secrets.sh (same folder) and fill in a real token:
#     cp secrets.example.sh secrets.sh
#     python3 -c "import secrets; print(secrets.token_urlsafe(32))"
#
# secrets.sh is gitignored -- never commit it. This is the value you'll also
# paste into Claude's custom connector "Request headers" as:
#     Authorization: Bearer <the same value>
export MCP_ADMIN_TOKEN=change-me
