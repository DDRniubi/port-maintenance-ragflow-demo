"""Generate new deployment secrets; never copy local demo-machine credentials."""
from pathlib import Path
import secrets
from runtime import ROOT

path=ROOT/'deploy/ragflow/.env'
if path.exists():raise SystemExit('Existing .env retained; refusing to rotate database passwords.')
data=dict(DOC_ENGINE='infinity',RAGFLOW_IMAGE='infiniflow/ragflow:v1.0.0',DB_TYPE='mysql',MYSQL_HOST='mysql',MYSQL_PORT='3306',MYSQL_USER='root',MYSQL_DBNAME='rag_flow',MYSQL_PASSWORD=secrets.token_hex(24),MINIO_HOST='minio',MINIO_USER='rag_flow',MINIO_PASSWORD=secrets.token_hex(24),MINIO_BUCKET='ragflow',INFINITY_HOST='infinity',KVROCKS_HOST='kvrocks',KVROCKS_PORT='6379',REDIS_PASSWORD=secrets.token_hex(24),NATS_HOST='nats',NATS_PORT='4222',CLICKHOUSE_HOST='clickhouse',CLICKHOUSE_TCP_PORT='9000',CLICKHOUSE_DATABASE='rag_flow',CLICKHOUSE_USER='ragflow',CLICKHOUSE_PASSWORD=secrets.token_hex(24),RAGFLOW_HOST='0.0.0.0',TZ='Asia/Shanghai',REGISTER_ENABLED='1')
path.write_text('\n'.join(f'{k}={v}' for k,v in data.items())+'\n',encoding='utf-8')
print('Created deploy/ragflow/.env with new random passwords. Existing services were not contacted.')
