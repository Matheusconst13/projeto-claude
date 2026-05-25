#!/bin/bash
# =============================================================
#  setup_aws.sh — Provisiona a infraestrutura AWS do MVP
#  Execute UMA VEZ para criar os recursos necessários.
#
#  Pré-requisitos:
#    aws configure  (credenciais com permissões DynamoDB, SQS, Lambda, IAM)
# =============================================================

set -e

REGION="us-east-1"
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
PREFIX="pagamentos"

echo "🚀 Criando infraestrutura AWS para $PREFIX..."
echo "   Conta: $ACCOUNT_ID | Região: $REGION"

# ── 1. DynamoDB — tabela de usuários ─────────────────────────
echo ""
echo "📦 [1/5] Criando tabela DynamoDB: $PREFIX-users"
aws dynamodb create-table \
    --table-name "$PREFIX-users" \
    --attribute-definitions AttributeName=id,AttributeType=S \
    --key-schema AttributeName=id,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST \
    --region $REGION \
    2>/dev/null || echo "  (tabela já existe, ignorando)"

# ── 2. DynamoDB — tabela de pagamentos ───────────────────────
echo "📦 [2/5] Criando tabela DynamoDB: $PREFIX-payments"
aws dynamodb create-table \
    --table-name "$PREFIX-payments" \
    --attribute-definitions AttributeName=id,AttributeType=S \
    --key-schema AttributeName=id,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST \
    --region $REGION \
    2>/dev/null || echo "  (tabela já existe, ignorando)"

# ── 3. SQS — fila de pagamentos ──────────────────────────────
echo "📬 [3/5] Criando fila SQS: $PREFIX-queue"
QUEUE_URL=$(aws sqs create-queue \
    --queue-name "$PREFIX-queue" \
    --attributes VisibilityTimeout=30,MessageRetentionPeriod=86400 \
    --region $REGION \
    --query QueueUrl --output text)
echo "  SQS URL: $QUEUE_URL"

# ── 4. IAM Role para a Lambda ────────────────────────────────
echo "🔑 [4/5] Criando IAM Role: $PREFIX-lambda-role"
aws iam create-role \
    --role-name "$PREFIX-lambda-role" \
    --assume-role-policy-document '{
        "Version":"2012-10-17",
        "Statement":[{
            "Effect":"Allow",
            "Principal":{"Service":"lambda.amazonaws.com"},
            "Action":"sts:AssumeRole"
        }]
    }' \
    2>/dev/null || echo "  (role já existe, ignorando)"

# Políticas necessárias: DynamoDB + SQS + CloudWatch Logs
aws iam attach-role-policy \
    --role-name "$PREFIX-lambda-role" \
    --policy-arn arn:aws:iam::aws:policy/AmazonDynamoDBFullAccess 2>/dev/null || true
aws iam attach-role-policy \
    --role-name "$PREFIX-lambda-role" \
    --policy-arn arn:aws:iam::aws:policy/AmazonSQSFullAccess 2>/dev/null || true
aws iam attach-role-policy \
    --role-name "$PREFIX-lambda-role" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole 2>/dev/null || true

ROLE_ARN="arn:aws:iam::$ACCOUNT_ID:role/$PREFIX-lambda-role"
echo "  Role ARN: $ROLE_ARN"

# Aguarda a role propagar
echo "  Aguardando propagação da IAM role (10s)..."
sleep 10

# ── 5. Lambda Worker ─────────────────────────────────────────
echo "⚡ [5/5] Fazendo deploy da Lambda worker"

# Empacota o handler + dependências da app
pip install boto3 pydantic python-dateutil -t lambda_pkg/ -q
cp lambda_handler.py lambda_pkg/
cp -r app/ lambda_pkg/app/
cd lambda_pkg && zip -qr ../lambda.zip . && cd ..

QUEUE_ARN=$(aws sqs get-queue-attributes \
    --queue-url "$QUEUE_URL" \
    --attribute-names QueueArn \
    --query Attributes.QueueArn --output text)

# Cria ou atualiza a função
aws lambda create-function \
    --function-name "$PREFIX-worker" \
    --runtime python3.11 \
    --handler lambda_handler.handler \
    --role "$ROLE_ARN" \
    --zip-file fileb://lambda.zip \
    --timeout 30 \
    --environment "Variables={
        AWS_REGION=$REGION,
        DYNAMO_USERS_TABLE=$PREFIX-users,
        DYNAMO_PAY_TABLE=$PREFIX-payments
    }" \
    --region $REGION \
    2>/dev/null || \
aws lambda update-function-code \
    --function-name "$PREFIX-worker" \
    --zip-file fileb://lambda.zip \
    --region $REGION \
   

# Conecta SQS como trigger da Lambda
aws lambda create-event-source-mapping \
    --function-name "$PREFIX-worker" \
    --event-source-arn "$QUEUE_ARN" \
    --batch-size 5 \
    --region $REGION \
    2>/dev/null || echo "  (trigger SQS já existe)"

# ── Resumo ───────────────────────────────────────────────────
echo ""
echo "✅ Infraestrutura criada! Configure seu .env:"
echo ""
echo "  AWS_REGION=$REGION"
echo "  DYNAMO_USERS_TABLE=$PREFIX-users"
echo "  DYNAMO_PAY_TABLE=$PREFIX-payments"
echo "  SQS_QUEUE_URL=$QUEUE_URL"
echo ""
echo "Para rodar a API localmente apontando para AWS:"
echo "  export AWS_REGION=$REGION"
echo "  export DYNAMO_USERS_TABLE=$PREFIX-users"
echo "  export DYNAMO_PAY_TABLE=$PREFIX-payments"
echo "  export SQS_QUEUE_URL=$QUEUE_URL"
echo "  uvicorn main:app --reload"
