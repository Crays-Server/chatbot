import json
import os
from uuid import UUID


class SQSJobs:
    def __init__(self,queue_url,client=None):
        if client is None:
            import boto3
            from botocore.config import Config
            client=boto3.client('sqs',config=Config(connect_timeout=3,read_timeout=25,retries={'max_attempts':2}))
        self.client,self.url=client,queue_url

    def submit(self,document_id):
        UUID(document_id)
        self.client.send_message(QueueUrl=self.url,MessageBody=json.dumps({'version':1,'document_id':document_id}))

    def once(self,service):
        response=self.client.receive_message(QueueUrl=self.url,MaxNumberOfMessages=1,WaitTimeSeconds=20,VisibilityTimeout=180)
        for message in response.get('Messages',[]):
            payload=json.loads(message['Body'])
            if set(payload)!={'version','document_id'} or payload['version']!=1:
                raise ValueError('Invalid ingestion job')
            UUID(payload['document_id'])
            if service.process(payload['document_id']):
                self.client.delete_message(QueueUrl=self.url,ReceiptHandle=message['ReceiptHandle'])


def make_jobs():
    mode=os.environ.get('INGESTION_JOBS','local')
    if mode=='local':
        return None
    if mode=='sqs':
        return SQSJobs(os.environ['INGESTION_QUEUE_URL'])
    raise ValueError('Unknown INGESTION_JOBS')
