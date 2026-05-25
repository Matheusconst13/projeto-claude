"""
Camada de persistência — DynamoDB via boto3 (modo AWS)
ou dicts em memória (modo local sem variáveis de ambiente).

Variáveis de ambiente para modo AWS:
  AWS_REGION         ex: us-east-1
  DYNAMO_USERS_TABLE ex: pagamentos-users
  DYNAMO_PAY_TABLE   ex: pagamentos-payments
"""

import os
import boto3
from typing import Optional
from app.models import User, Payment, PaymentStatus
from datetime import datetime

# ── Detecta modo de execução ──────────────────────────────────
_AWS_MODE = bool(os.environ.get("DYNAMO_USERS_TABLE"))

if _AWS_MODE:
    _region = os.environ.get("AWS_REGION", "us-east-1")
    _dynamo = boto3.resource("dynamodb", region_name=_region)
    _users_table = _dynamo.Table(os.environ["DYNAMO_USERS_TABLE"])
    _pay_table   = _dynamo.Table(os.environ["DYNAMO_PAY_TABLE"])
    print("✅ Modo AWS — DynamoDB conectado")
else:
    # Fallback local — dicts em memória
    _users_mem:    dict = {}
    _payments_mem: dict = {}
    print("⚠️  Modo LOCAL — usando memória (sem AWS)")


# ── Helpers de conversão (DynamoDB → modelo) ─────────────

def _user_from_item(item: dict) -> User:
    return User(
        id=item["id"],
        name=item["name"],
        email=item["email"],
        limite=float(item.get("limite", 1000.0)),
        created_at=datetime.fromisoformat(item["created_at"]),
    )

def _payment_from_item(item: dict) -> Payment:
    return Payment(
        id=item["id"],
        user_id=item["user_id"],
        amount=float(item["amount"]),
        description=item["description"],
        status=PaymentStatus(item["status"]),
        created_at=datetime.fromisoformat(item["created_at"]),
        updated_at=datetime.fromisoformat(item["updated_at"]),
    )


# ── Usuários ──────────────────────────────────────────────

def save_user(user: User) -> User:
    if _AWS_MODE:
        _users_table.put_item(Item={
            "id":         user.id,
            "name":       user.name,
            "email":      user.email,
            "limite":     str(user.limite),
            "created_at": user.created_at.isoformat(),
        })
    else:
        _users_mem[user.id] = user
    return user

def get_user(user_id: str) -> Optional[User]:
    if _AWS_MODE:
        resp = _users_table.get_item(Key={"id": user_id})
        item = resp.get("Item")
        return _user_from_item(item) if item else None
    return _users_mem.get(user_id)

def list_users() -> list[User]:
    if _AWS_MODE:
        resp = _users_table.scan()
        return [_user_from_item(i) for i in resp.get("Items", [])]
    return list(_users_mem.values())


# ── Pagamentos ────────────────────────────────────────────

def get_total_spent(user_id: str) -> float:
    payments = list_payments()
    return sum(
        p.amount for p in payments
        if p.user_id == user_id
        and p.status.value in ("approved", "pending", "processing")
    )

def save_payment(payment: Payment) -> Payment:
    if _AWS_MODE:
        _pay_table.put_item(Item={
            "id":          payment.id,
            "user_id":     payment.user_id,
            "amount":      str(payment.amount),
            "description": payment.description,
            "status":      payment.status.value,
            "created_at":  payment.created_at.isoformat(),
            "updated_at":  payment.updated_at.isoformat(),
        })
    else:
        _payments_mem[payment.id] = payment
    return payment

def get_payment(payment_id: str) -> Optional[Payment]:
    if _AWS_MODE:
        resp = _pay_table.get_item(Key={"id": payment_id})
        item = resp.get("Item")
        return _payment_from_item(item) if item else None
    return _payments_mem.get(payment_id)

def list_payments() -> list[Payment]:
    if _AWS_MODE:
        resp = _pay_table.scan()
        return [_payment_from_item(i) for i in resp.get("Items", [])]
    return list(_payments_mem.values())

def update_payment_status(payment_id: str, status: PaymentStatus) -> Optional[Payment]:
    if _AWS_MODE:
        now = datetime.utcnow().isoformat()
        _pay_table.update_item(
            Key={"id": payment_id},
            UpdateExpression="SET #s = :s, updated_at = :u",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":s": status.value, ":u": now},
        )
        return get_payment(payment_id)
    else:
        p = _payments_mem.get(payment_id)
        if p:
            p.status = status
            p.updated_at = datetime.utcnow()
        return p
