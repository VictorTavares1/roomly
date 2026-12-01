"""Comandos de administração.

Uso: python -m app.cli create-admin --name "Nome" --email admin@exemplo.pt
"""

import argparse
import getpass
import sys

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import engine
from app.core.security import hash_password
from app.models.user import User, UserRole
from app.schemas.auth import PASSWORD_MAX, PASSWORD_MIN, ProfileUpdate


def create_admin(db: Session, name: str, email: str, password: str) -> User:
    try:
        profile = ProfileUpdate(name=name, email=email)
    except ValidationError:
        raise ValueError("Nome ou email inválido.") from None
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        raise ValueError(f"A password tem de ter entre {PASSWORD_MIN} e {PASSWORD_MAX} caracteres.")
    normalized = profile.email.lower()
    if db.scalar(select(User).where(User.email == normalized)):
        raise ValueError("Já existe um utilizador com esse email.")
    user = User(
        name=profile.name,
        email=normalized,
        password_hash=hash_password(password),
        role=UserRole.admin,
    )
    db.add(user)
    db.commit()
    return user


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    admin = commands.add_parser("create-admin", help="cria uma conta de administrador")
    admin.add_argument("--name", required=True)
    admin.add_argument("--email", required=True)
    args = parser.parse_args()

    # A password é pedida sem aparecer no ecrã nem no histórico do terminal.
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repete a password: "):
        sys.exit("As passwords não coincidem.")

    with Session(engine) as db:
        try:
            create_admin(db, args.name, args.email, password)
        except ValueError as error:
            sys.exit(str(error))
    print("Administrador criado.")


if __name__ == "__main__":
    main()
