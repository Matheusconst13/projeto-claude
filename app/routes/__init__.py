from fastapi import APIRouter, HTTPException
from app.models import User, UserCreate, Payment, PaymentCreate
import app.services as db
import app.queue as queue

router = APIRouter()


# ── Usuários ──────────────────────────────────────────────

@router.post("/users", response_model=User, status_code=201)
def criar_usuario(body: UserCreate):
    user = User(name=body.name, email=body.email, limite=body.limite)
    return db.save_user(user)


@router.get("/users", response_model=list[User])
def listar_usuarios():
    return db.list_users()


# ── Pagamentos ────────────────────────────────────────────

@router.post("/payments", response_model=Payment, status_code=201)
def criar_pagamento(body: PaymentCreate):
    # Valida se usuário existe
    user = db.get_user(body.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")

    # Verifica limite disponível
    total_gasto = db.get_total_spent(body.user_id)
    if total_gasto + body.amount > user.limite:
        disponivel = user.limite - total_gasto
        raise HTTPException(
            status_code=400,
            detail=f"Limite insuficiente. Disponível: R$ {disponivel:.2f} | Solicitado: R$ {body.amount:.2f}"
        )

    payment = Payment(
        user_id=body.user_id,
        amount=body.amount,
        description=body.description,
    )
    db.save_payment(payment)

    # Publica na fila assíncrona (SQS)
    queue.enqueue(payment.id)

    return payment


@router.get("/payments", response_model=list[Payment])
def listar_pagamentos():
    return db.list_payments()


@router.get("/payments/{payment_id}", response_model=Payment)
def consultar_pagamento(payment_id: str):
    payment = db.get_payment(payment_id)
    if not payment:
        raise HTTPException(status_code=404, detail="Pagamento não encontrado")
    return payment
