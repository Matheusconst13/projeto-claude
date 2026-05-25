"""
Fila de pagamentos — SQS (modo AWS) ou deque local (modo local).

Variável de ambiente para modo AWS:
  SQS_QUEUE_URL  ex: https://sqs.us-east-1.amazonaws.com/123/pagamentos-queue
"""

import os
import asyncio
import random
from app.models import PaymentStatus

_AWS_MODE = bool(os.environ.get("SQS_QUEUE_URL"))

if _AWS_MODE:
    import boto3
    _sqs = boto3.client("sqs", region_name=os.environ.get("AWS_REGION", "us-east-1"))
    _queue_url = os.environ["SQS_QUEUE_URL"]
    print("✅ Modo AWS — SQS conectado")
else:
    from collections import deque
    _local_queue: deque = deque()
    print("⚠️  Modo LOCAL — fila em memória")


def enqueue(payment_id: str) -> None:
    if _AWS_MODE:
        _sqs.send_message(QueueUrl=_queue_url, MessageBody=payment_id)
    else:
        _local_queue.append(payment_id)


async def worker():
    import app.services as db

    while True:
        if _AWS_MODE:
            resp = _sqs.receive_message(
                QueueUrl=_queue_url,
                MaxNumberOfMessages=5,
                WaitTimeSeconds=5,
            )
            messages = resp.get("Messages", [])
            for msg in messages:
                payment_id = msg["Body"]
                _process(db, payment_id)
                _sqs.delete_message(QueueUrl=_queue_url, ReceiptHandle=msg["ReceiptHandle"])
        else:
            if _local_queue:
                payment_id = _local_queue.popleft()
                _process(db, payment_id)

        await asyncio.sleep(0.5)


def _process(db, payment_id: str):
    payment = db.get_payment(payment_id)
    if payment and payment.status == PaymentStatus.PENDING:
        db.update_payment_status(payment_id, PaymentStatus.PROCESSING)
        print(f"[WORKER] Processando {payment_id[:8]}...")
        import time; time.sleep(random.uniform(0.5, 2))
        final = PaymentStatus.APPROVED if random.random() > 0.1 else PaymentStatus.REJECTED
        db.update_payment_status(payment_id, final)
        print(f"[WORKER] {payment_id[:8]} → {final.value}")
