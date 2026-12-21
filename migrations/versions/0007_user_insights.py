"""用户管理增强：登录 IP 与邀请码使用记录。

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-13

- users.last_login_ip：管理员在用户详情里排查登录问题。
- invite_redemptions：记录哪个账号用了哪个邀请码，邀请码列表可反查使用者。
  不放 users.invite_id：invites 已引用 users，反向引用会形成外键环。
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("last_login_ip", sa.String(length=64), nullable=True),
    )

    op.create_table(
        "invite_redemptions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("invite_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["invite_id"], ["invites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_invite_redemptions_invite_id", "invite_redemptions", ["invite_id"])
    op.create_index(
        "ix_invite_redemptions_user_id", "invite_redemptions", ["user_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_invite_redemptions_user_id", table_name="invite_redemptions")
    op.drop_index("ix_invite_redemptions_invite_id", table_name="invite_redemptions")
    op.drop_table("invite_redemptions")

    op.drop_column("users", "last_login_ip")
