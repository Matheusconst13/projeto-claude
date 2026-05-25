"""
Lambda Handler — acionado automaticamente pelo SQS trigger.

Como funciona na AWS:
  1. FastAPI recebe POST /payments e chama queue.enqueue(payment_id)
  2. SQS recebe a mensagem
  3. Esta Lambda é invocada pelo SQS trigger com até 10 mensagens por vez
  4. A Lambda processa e atualiza o status no DynamoDB

Deploy:
  zip lambda.zip lambda_handler.py app/models/__init__.py app/services/__init__.py
  aws lambda create-function --function-name pagamentos-worker \
      --runtime python3.11 --handler lambda_handler.handler \
      --role arn:aws:iam::ACCOUNT:role/lambda-sqs-dynamo-role \
      --zip-file fileb://lambda.zip \
      --environment Variables="{
          AWS_REGION=us-east-1,
          DYNAMO_USERS_TABLE=pagamentos-users,
          DYNAMO_PAY_TABLE=pagamentos-payments
      }"

  # Adicionar o SQS como trigger:
  aws lambda create-event-source-mapping \
      --function-name pagamentos-worker \
      --event-source-arn arn:aws:sqs:us-east-1:ACCOUNT:pagamentos-queue \
      --batch-size 5
"""

import random
import time
import os
import boto3
from app.models import PaymentStatus
import app.services as db


def handler(event, context):
    """
    Ponto de entrada da Lambda.
    `event["Records"]` contém as mensagens do SQS (até batch_size mensagens).
    """
    processed = 0
    failed    = []

    for record in event.get("Records", []):
        payment_id = record["body"]
        try:
            _process_payment(payment_id)
            processed += 1
        except Exception as e:
            print(f"[LAMBDA] Erro ao processar {payment_id}: {e}")
            # Retornar na lista de falhas faz o SQS retentar a mensagem
            failed.append({"itemIdentifier": record["messageId"]})

    print(f"[LAMBDA] Processados: {processed}, Falhas: {len(failed)}")

    # Partial batch response — só re-tenta as mensagens que falharam
    if failed:
        return {"batchItemFailures": failed}


def _process_payment(payment_id: str):
    payment = db.get_payment(payment_id)
    if not payment:
        print(f"[LAMBDA] Pagamento não encontrado: {payment_id}")
        return

    if payment.status != PaymentStatus.PENDING:
        print(f"[LAMBDA] Pagamento {payment_id[:8]} já processado ({payment.status}), ignorando.")
        return

    # Marca como processando
    db.update_payment_status(payment_id, PaymentStatus.PROCESSING)
    print(f"[LAMBDA] Processando {payment_id[:8]}...")

    # Simula processamento
    time.sleep(random.uniform(0.5, 2))

    # Verifica limite do usuário
    user = db.get_user(payment.user_id)
    if user:
        all_payments = db.list_payments()
        total_gasto = sum(
            p.amount for p in all_payments
            if p.user_id == payment.user_id
            and p.id != payment_id
            and p.status.value == "approved"
        )
        if total_gasto + payment.amount > user.limite:
            final = PaymentStatus.REJECTED
            print(f"[LAMBDA] {payment_id[:8]} → REJECTED (limite excedido: R$ {total_gasto:.2f} + R$ {payment.amount:.2f} > R$ {user.limite:.2f})")
        else:
            final = PaymentStatus.APPROVED
            print(f"[LAMBDA] {payment_id[:8]} → APPROVED (R$ {total_gasto + payment.amount:.2f} / R$ {user.limite:.2f})")
    else:
        final = PaymentStatus.REJECTED
        print(f"[LAMBDA] {payment_id[:8]} → REJECTED (usuário não encontrado)")

    db.update_payment_status(payment_id, final)
