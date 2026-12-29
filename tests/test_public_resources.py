#// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
#// SPDX-License-Identifier: Apache-2.0
import os

os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ["AWS_REGION"] = "us-east-1"

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws

from cloudsaga.scenarios import public_resources

BLOCK_ALL = {
    "BlockPublicAcls": True,
    "IgnorePublicAcls": True,
    "BlockPublicPolicy": True,
    "RestrictPublicBuckets": True,
}


@pytest.fixture
def s3_env(monkeypatch):
    with mock_aws():
        monkeypatch.setattr(public_resources, "sts", boto3.client("sts"))
        monkeypatch.setattr(public_resources, "region", "us-east-1")
        s3 = boto3.client("s3", region_name="us-east-1")
        account = boto3.client("sts").get_caller_identity()["Account"]
        yield s3, account


def test_public_access_block_calls_target_new_bucket(s3_env, monkeypatch):
    s3, account = s3_env
    new_bucket = "cloudsaga-permission-test-" + account + "-abc123"
    targets = []
    real_client = boto3.client

    def recording_client(*args, **kwargs):
        client = real_client(*args, **kwargs)
        if args and args[0] == "s3":
            for operation in ("PutPublicAccessBlock", "DeletePublicAccessBlock"):
                client.meta.events.register(
                    "before-parameter-build.s3." + operation,
                    lambda params, **kw: targets.append(params["Bucket"]),
                )
        return client

    monkeypatch.setattr(public_resources.boto3, "client", recording_client)
    public_resources.s3_check("abc123")

    assert targets == [new_bucket, new_bucket]
    assert new_bucket in [b["Name"] for b in s3.list_buckets()["Buckets"]]


def test_existing_unsuffixed_bucket_keeps_public_access_block(s3_env):
    s3, account = s3_env
    existing = "cloudsaga-permission-test-" + account
    s3.create_bucket(Bucket=existing)
    s3.put_public_access_block(Bucket=existing, PublicAccessBlockConfiguration=BLOCK_ALL)

    public_resources.s3_check("abc123")

    try:
        config = s3.get_public_access_block(Bucket=existing)["PublicAccessBlockConfiguration"]
    except ClientError as error:
        pytest.fail("Public Access Block was removed from existing bucket: %s" % error)
    assert config == BLOCK_ALL
