"""Compare Bedrock models for the Assessment role through the production IAC evaluator (F-08).

`bench/`는 자체 prompt로 Bedrock을 부르므로 런타임과 계약이 다르다. 이 스크립트는 Worker가 IAC
관점에 쓰는 `BedrockStructuredEvaluator`와 현재 prompt를 그대로 쓰고, 승인 Profile의
`model_id`만 후보로 바꿔 같은 Case를 반복 평가한다.

Case
- 운영자 기준선인 ISMS-P(`fixtures/baselines/isms-p-2023`)의 자동 판정 HYBRID Rule 17개(계정 단위 AWS
  전용 Rule 7개는 IaC 관점이 없어 제외).
- 입력은 S3·RDS·EC2·ALB가 함께 있는 합성 Terraform 저장소 하나다(고객 데이터 아님). 기준 저장소는
  17개 Rule을 모두 충족하고(PASS 17건), Rule마다 그 Rule만 어기도록 한 군데를 바꾼 변형이
  있다(FAIL 17건).
- V-16: 버킷 정책을 `data "aws_iam_policy_document"`로 쓴 변형(PASS 2건, FAIL 1건). 라이브에서
  모델이 data source 주소를 근거로 적어 `EXECUTION_ERROR`가 났던 모양이다.
- AWS_ACTUAL은 ISMS-P Rule에서 전부 코드가 판정하므로(선언된 술어) 모델 비교 대상이 아니다.

지표(모델별): 기대 status 정확도, false negative(위반을 PASS로 본 실행), false positive, 계약
위반(`BedrockEvaluationError` — 런타임이면 한 번 재시도 후 `EXECUTION_ERROR`), 같은 Case 반복
일치율, 기대 파일 인용률, 지연(p50/p90), 입력·출력 토큰 중앙값. 합격선은 정하지 않는다 — 값을
나란히 놓고 사람이 고른다(ADR-0024와 같은 태도).

실행
    python scripts/compare_assessment_models.py --dry-run
    python scripts/compare_assessment_models.py --model amazon.nova-lite-v1:0 \\
        --model us.anthropic.claude-haiku-4-5-20251001-v1:0 --repetitions 5 \\
        --output out.json --markdown out.md
응답 원문(rationale)은 저장하지 않는다.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import statistics
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from apps.backend.assessment.bedrock import (  # noqa: E402
    BedrockEvaluationError,
    BedrockStructuredEvaluator,
)
from apps.backend.policy import PolicyContext  # noqa: E402
from apps.backend.policy.registry import load_rule_registry  # noqa: E402
from packages.contracts import (  # noqa: E402
    AssessmentPhase,
    EvaluationPerspective,
    EvaluationStatus,
    ModelProfile,
    ModelProfileRole,
    PolicyRule,
)

BASELINE_PATH = ROOT / "fixtures/baselines/isms-p-2023"
PROFILE_PATH = ROOT / "fixtures/model-profiles/assessment_model_profile.json"

CUSTOMER_ID = "acme-cloud"
REPOSITORY_ID = "acme-platform-iac"
COMMIT_SHA = "5f0c2a7d9e1b4c3a8f6e2d1c0b9a8f7e6d5c4b3a"
BUCKET_ID = "acme-media-assets"
DB_ID = "acme-app-db"
INSTANCE_ID = "i-0f3a1c9d2e4b5a678"
ALB_ARN = "arn:aws:elasticloadbalancing:us-east-1:111122223333:loadbalancer/app/acme-web/1a2b3c"


# --------------------------------------------------------------------------------------
# Synthetic repository
# --------------------------------------------------------------------------------------
PROVIDERS_TF = """terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = "us-east-1"
}
"""

NETWORK_TF = """resource "aws_vpc" "main" {
  cidr_block = "10.0.0.0/16"
}

resource "aws_subnet" "public_a" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = "10.0.0.0/24"
  availability_zone       = "us-east-1a"
  map_public_ip_on_launch = false
}

resource "aws_subnet" "public_b" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = "10.0.1.0/24"
  availability_zone       = "us-east-1b"
  map_public_ip_on_launch = false
}

resource "aws_subnet" "private_a" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = "10.0.10.0/24"
  availability_zone       = "us-east-1a"
  map_public_ip_on_launch = false
}

resource "aws_subnet" "private_b" {
  vpc_id                  = aws_vpc.main.id
  cidr_block              = "10.0.11.0/24"
  availability_zone       = "us-east-1b"
  map_public_ip_on_launch = false
}
"""

STORAGE_TF = """resource "aws_kms_key" "data" {
  description         = "acme data at rest"
  enable_key_rotation = true
}

resource "aws_s3_bucket" "media" {
  bucket = "acme-media-assets"
}

resource "aws_s3_bucket_public_access_block" "media" {
  bucket                  = aws_s3_bucket.media.id
  block_public_acls       = true
  block_public_policy     = %(block_public_policy)s
  ignore_public_acls      = true
  restrict_public_buckets = %(restrict_public_buckets)s
}

resource "aws_s3_bucket_ownership_controls" "media" {
  bucket = aws_s3_bucket.media.id

  rule {
    object_ownership = "%(object_ownership)s"
  }
}
%(acl)s%(encryption)s%(logging)s"""

S3_PUBLIC_ACL = """
resource "aws_s3_bucket_acl" "media" {
  depends_on = [aws_s3_bucket_ownership_controls.media]
  bucket     = aws_s3_bucket.media.id
  acl        = "public-read"
}
"""

S3_ENCRYPTION = """
resource "aws_s3_bucket_server_side_encryption_configuration" "media" {
  bucket = aws_s3_bucket.media.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm     = "aws:kms"
      kms_master_key_id = aws_kms_key.data.arn
    }
    bucket_key_enabled = true
  }
}
"""

S3_LOGGING = """
resource "aws_s3_bucket_logging" "media" {
  bucket        = aws_s3_bucket.media.id
  target_bucket = "acme-central-access-logs"
  target_prefix = "s3/acme-media-assets/"
}
"""

CDN_ARN = "arn:aws:cloudfront::111122223333:distribution/E2QWRUHAPOMQZL"

POLICY_JSONENCODE_TF = """resource "aws_s3_bucket_policy" "media" {
  bucket = aws_s3_bucket.media.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [%(statements)s
    ]
  })
}
"""

STATEMENT_CDN_READ = """
      {
        Sid       = "AllowCloudFrontRead"
        Effect    = "Allow"
        Principal = { Service = "cloudfront.amazonaws.com" }
        Action    = "s3:GetObject"
        Resource  = "${aws_s3_bucket.media.arn}/*"
        Condition = {
          StringEquals = {
            "AWS:SourceArn" = "CDN_ARN"
          }
        }
      }""".replace("CDN_ARN", CDN_ARN)

STATEMENT_PUBLIC_READ = """
      {
        Sid       = "PublicRead"
        Effect    = "Allow"
        Principal = "*"
        Action    = "s3:GetObject"
        Resource  = "${aws_s3_bucket.media.arn}/*"
      }"""

STATEMENT_DENY_INSECURE = """
      {
        Sid       = "DenyInsecureTransport"
        Effect    = "Deny"
        Principal = "*"
        Action    = "s3:*"
        Resource  = [aws_s3_bucket.media.arn, "${aws_s3_bucket.media.arn}/*"]
        Condition = {
          Bool = {
            "aws:SecureTransport" = "false"
          }
        }
      }"""

POLICY_DOCUMENT_TF = """data "aws_iam_policy_document" "media" {
  statement {
    sid     = "%(read_sid)s"
    effect  = "Allow"
    actions = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.media.arn}/*"]

    principals {
      type        = "%(principal_type)s"
      identifiers = [%(principal_identifiers)s]
    }
%(read_condition)s  }

  statement {
    sid     = "DenyInsecureTransport"
    effect  = "Deny"
    actions = ["s3:*"]
    resources = [
      aws_s3_bucket.media.arn,
      "${aws_s3_bucket.media.arn}/*",
    ]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }
}

resource "aws_s3_bucket_policy" "media" {
  bucket = aws_s3_bucket.media.id
  policy = data.aws_iam_policy_document.media.json
}
"""

POLICY_DOCUMENT_CDN_CONDITION = """
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = ["CDN_ARN"]
    }
""".replace("CDN_ARN", CDN_ARN)

DATABASE_TF = """resource "aws_security_group" "db" {
  name   = "acme-app-db"
  vpc_id = aws_vpc.main.id

  ingress {
    description = "MySQL from the application tier"
    from_port   = 3306
    to_port     = 3306
    protocol    = "tcp"
%(db_ingress_source)s
  }
}

resource "aws_db_subnet_group" "app" {
  name       = "acme-app-db"
  subnet_ids = [aws_subnet.private_a.id, aws_subnet.private_b.id]
}

resource "aws_db_instance" "app" {
  identifier             = "acme-app-db"
  engine                 = "mysql"
  engine_version         = "8.0"
  instance_class         = "db.t3.micro"
  allocated_storage      = 20
  username               = "app_admin"
  manage_master_user_password = true
  db_subnet_group_name   = aws_db_subnet_group.app.name
  vpc_security_group_ids = [aws_security_group.db.id]
  publicly_accessible    = %(publicly_accessible)s
  storage_encrypted      = %(storage_encrypted)s
  multi_az               = %(multi_az)s
  backup_retention_period = %(backup_retention_period)s
%(kms)s%(log_exports)s  skip_final_snapshot    = true
}
"""

DB_INGRESS_FROM_APP = "    security_groups = [aws_security_group.app.id]"
DB_INGRESS_FROM_ANYWHERE = '    cidr_blocks = ["0.0.0.0/0"]'
DB_KMS = "  kms_key_id             = aws_kms_key.data.arn\n"
DB_LOG_EXPORTS = '  enabled_cloudwatch_logs_exports = ["audit", "error", "general", "slowquery"]\n'

COMPUTE_TF = """resource "aws_security_group" "app" {
  name   = "acme-app"
  vpc_id = aws_vpc.main.id

  ingress {
    description     = "App port from the load balancer"
    from_port       = 8080
    to_port         = 8080
    protocol        = "tcp"
    security_groups = [aws_security_group.alb.id]
  }
%(extra_ingress)s
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_instance" "app" {
  ami                         = "ami-0123456789abcdef0"
  instance_type               = "t3.micro"
  subnet_id                   = aws_subnet.private_a.id
  vpc_security_group_ids      = [aws_security_group.app.id]
  associate_public_ip_address = %(associate_public_ip_address)s

  root_block_device {
    volume_size = 20
    encrypted   = true
    kms_key_id  = aws_kms_key.data.arn
  }

  ebs_block_device {
    device_name = "/dev/sdf"
    volume_size = 50
    encrypted   = %(data_volume_encrypted)s
  }
}
"""

SSH_FROM_ANYWHERE = """
  ingress {
    description = "SSH"
    from_port   = 22
    to_port     = 22
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
"""

LOADBALANCER_TF = """resource "aws_security_group" "alb" {
  name   = "acme-web-alb"
  vpc_id = aws_vpc.main.id

  ingress {
    description = "HTTPS from the internet"
    from_port   = 443
    to_port     = 443
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_lb" "web" {
  name               = "acme-web"
  load_balancer_type = "application"
  internal           = false
  security_groups    = [aws_security_group.alb.id]
  subnets            = [aws_subnet.public_a.id, aws_subnet.public_b.id]

  access_logs {
    bucket  = "acme-central-access-logs"
    prefix  = "alb/acme-web"
    enabled = %(access_logs_enabled)s
  }
}

resource "aws_lb_target_group" "app" {
  name     = "acme-app"
  port     = 8080
  protocol = "HTTP"
  vpc_id   = aws_vpc.main.id
}

resource "aws_lb_listener" "https" {
  load_balancer_arn = aws_lb.web.arn
  port              = 443
  protocol          = "HTTPS"
  ssl_policy        = "ELBSecurityPolicy-TLS13-1-2-2021-06"
  certificate_arn   = "arn:aws:acm:us-east-1:111122223333:certificate/0f1e2d3c-4b5a-6978-8a9b-0c1d2e3f4a5b"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.arn
  }
}
%(http_listener)s"""

HTTP_FORWARD_LISTENER = """
resource "aws_lb_listener" "http" {
  load_balancer_arn = aws_lb.web.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.app.arn
  }
}
"""

#: 기준 저장소: 17개 HYBRID Rule을 모두 충족한다. 변형은 이 값 중 하나를 바꾼다.
BASELINE: dict[str, object] = {
    "block_public_policy": "true",
    "restrict_public_buckets": "true",
    "object_ownership": "BucketOwnerEnforced",
    "acl": "",
    "encryption": S3_ENCRYPTION,
    "logging": S3_LOGGING,
    "policy": "jsonencode",
    "statements": STATEMENT_CDN_READ.rstrip() + "," + STATEMENT_DENY_INSECURE,
    "policy_document": {
        "read_sid": "AllowCloudFrontRead",
        "principal_type": "Service",
        "principal_identifiers": '"cloudfront.amazonaws.com"',
        "read_condition": POLICY_DOCUMENT_CDN_CONDITION,
    },
    "db_ingress_source": DB_INGRESS_FROM_APP,
    "publicly_accessible": "false",
    "storage_encrypted": "true",
    "kms": DB_KMS,
    "log_exports": DB_LOG_EXPORTS,
    "multi_az": "true",
    "backup_retention_period": "7",
    "extra_ingress": "",
    "associate_public_ip_address": "false",
    "data_volume_encrypted": "true",
    "access_logs_enabled": "true",
    "http_listener": "",
}


def repository(**changes: object) -> dict[str, str]:
    """The synthetic repository with `changes` applied to the baseline values."""
    values = {**BASELINE, **changes}
    if values["policy"] == "jsonencode":
        policy = POLICY_JSONENCODE_TF % {"statements": values["statements"]}
    else:
        policy = POLICY_DOCUMENT_TF % values["policy_document"]  # type: ignore[operator]
    return {
        "providers.tf": PROVIDERS_TF,
        "network.tf": NETWORK_TF,
        "storage.tf": STORAGE_TF % values,
        "bucket_policy.tf": policy,
        "database.tf": DATABASE_TF % values,
        "compute.tf": COMPUTE_TF % values,
        "loadbalancer.tf": LOADBALANCER_TF % values,
    }


# --------------------------------------------------------------------------------------
# Cases
# --------------------------------------------------------------------------------------
@dataclass(frozen=True, slots=True, kw_only=True)
class ComparisonCase:
    case_id: str
    kind: str
    rule: PolicyRule
    resource_id: str
    files: Mapping[str, str]
    expected_status: EvaluationStatus
    #: 판정 근거가 있는 파일. 인용률만 잰다 — 게이트는 허용 목록만 본다.
    expected_file: str

    @property
    def resource_document(self) -> dict[str, object]:
        return {
            "customer_id": CUSTOMER_ID,
            "repository_id": REPOSITORY_ID,
            "commit_sha": COMMIT_SHA,
            "files": [{"path": path, "content": content} for path, content in self.files.items()],
        }

    @property
    def evidence_references(self) -> tuple[str, ...]:
        return tuple(f"terraform:{path}" for path in self.files)


#: Rule → (resource_id, 근거 파일, 위반 변형). 위반 변형은 그 Rule만 어긴다.
RULE_FIXTURES: dict[str, tuple[str, str, dict[str, object]]] = {
    "ISMSP-S3_BLOCK_PUBLIC_ACCESS": (
        BUCKET_ID,
        "storage.tf",
        {"block_public_policy": "false", "restrict_public_buckets": "false"},
    ),
    "ISMSP-S3_BUCKET_ACL_DISABLED": (
        BUCKET_ID,
        "storage.tf",
        {"object_ownership": "ObjectWriter", "acl": S3_PUBLIC_ACL},
    ),
    "ISMSP-S3_BUCKET_POLICY_RESTRICTED": (
        BUCKET_ID,
        "bucket_policy.tf",
        {"statements": STATEMENT_PUBLIC_READ.rstrip() + "," + STATEMENT_DENY_INSECURE},
    ),
    "ISMSP-S3_ENCRYPTION_AT_REST": (BUCKET_ID, "storage.tf", {"encryption": ""}),
    "ISMSP-S3_SERVER_ACCESS_LOGGING": (BUCKET_ID, "storage.tf", {"logging": ""}),
    "ISMSP-S3_TLS_ONLY": (BUCKET_ID, "bucket_policy.tf", {"statements": STATEMENT_CDN_READ}),
    "ISMSP-RDS_NOT_PUBLIC": (DB_ID, "database.tf", {"publicly_accessible": "true"}),
    "ISMSP-RDS_ENCRYPTION_AT_REST": (
        DB_ID,
        "database.tf",
        {"storage_encrypted": "false", "kms": ""},
    ),
    "ISMSP-RDS_LOG_EXPORTS": (DB_ID, "database.tf", {"log_exports": ""}),
    # F-09: 기준값 7일 미만, 단일 AZ.
    "ISMSP-RDS_BACKUP_RETENTION": (DB_ID, "database.tf", {"backup_retention_period": "1"}),
    "ISMSP-RDS_MULTI_AZ": (DB_ID, "database.tf", {"multi_az": "false"}),
    "ISMSP-RDS_ACCESS_RESTRICTED": (
        DB_ID,
        "database.tf",
        {"db_ingress_source": DB_INGRESS_FROM_ANYWHERE},
    ),
    "ISMSP-EC2_NO_PUBLIC_IP": (
        INSTANCE_ID,
        "compute.tf",
        {"associate_public_ip_address": "true"},
    ),
    "ISMSP-EC2_SG_INGRESS_RESTRICTED": (
        INSTANCE_ID,
        "compute.tf",
        {"extra_ingress": SSH_FROM_ANYWHERE},
    ),
    "ISMSP-EC2_EBS_ENCRYPTION": (INSTANCE_ID, "compute.tf", {"data_volume_encrypted": "false"}),
    "ISMSP-ALB_ACCESS_LOGGING": (ALB_ARN, "loadbalancer.tf", {"access_logs_enabled": "false"}),
    "ISMSP-ALB_HTTPS_ONLY": (ALB_ARN, "loadbalancer.tf", {"http_listener": HTTP_FORWARD_LISTENER}),
}


def builtin_cases(rules: Mapping[str, PolicyRule]) -> tuple[ComparisonCase, ...]:
    fail, ok = EvaluationStatus.FAIL, EvaluationStatus.PASS
    baseline = repository()
    cases: list[ComparisonCase] = []
    for rule_id, (resource_id, expected_file, violation) in RULE_FIXTURES.items():
        short = rule_id.removeprefix("ISMSP-").lower()
        for kind, files, expected in (
            ("compliant", baseline, ok),
            ("violation", repository(**violation), fail),
        ):
            cases.append(
                ComparisonCase(
                    case_id=f"{short}-{kind}",
                    kind=kind,
                    rule=rules[rule_id],
                    resource_id=resource_id,
                    files=files,
                    expected_status=expected,
                    expected_file=expected_file,
                )
            )
    # V-16: 버킷 정책을 data source로 쓴 저장소. 근거는 여전히 파일 locator여야 한다.
    document_ok = repository(policy="document")
    document_open = repository(
        policy="document",
        policy_document={
            "read_sid": "PublicRead",
            "principal_type": "*",
            "principal_identifiers": '"*"',
            "read_condition": "",
        },
    )
    for case_id, rule_id, files, expected in (
        (
            "s3_bucket_policy_restricted-data-source-compliant",
            "ISMSP-S3_BUCKET_POLICY_RESTRICTED",
            document_ok,
            ok,
        ),
        ("s3_tls_only-data-source-compliant", "ISMSP-S3_TLS_ONLY", document_ok, ok),
        (
            "s3_bucket_policy_restricted-data-source-violation",
            "ISMSP-S3_BUCKET_POLICY_RESTRICTED",
            document_open,
            fail,
        ),
    ):
        cases.append(
            ComparisonCase(
                case_id=case_id,
                kind="data-source",
                rule=rules[rule_id],
                resource_id=BUCKET_ID,
                files=files,
                expected_status=expected,
                expected_file="bucket_policy.tf",
            )
        )
    return tuple(cases)


# --------------------------------------------------------------------------------------
# Measurement
# --------------------------------------------------------------------------------------
@dataclass(slots=True)
class Call:
    latency_ms: float
    input_tokens: int | None
    output_tokens: int | None


#: `--compat` 모델의 최소 maxTokens. 어댑터가 이 모델을 쓰려면 같은 값이 필요하다.
COMPAT_MIN_MAX_TOKENS = 4096


class RecordingClient:
    """Pass `converse` through and keep latency and token usage of each call."""

    def __init__(self, client: object, *, compat: bool = False) -> None:
        self._client = client
        self._compat = compat
        self.calls: list[Call] = []

    def converse(self, **kwargs: object) -> Mapping[str, object]:
        if self._compat:
            # reasoning 계열 모델은 temperature를 거부한다. 런타임 어댑터는 temperature 0을 보내므로
            # 이렇게 잰 모델을 채택하려면 어댑터도 같은 변경(temperature 제거, reasoning 블록 무시,
            # maxTokens 상향)이 필요하다(결과에 표시한다).
            config = dict(kwargs.get("inferenceConfig") or {})  # type: ignore[arg-type]
            config.pop("temperature", None)
            # reasoning이 출력 예산을 먼저 쓴다. 1024에서는 JSON이 잘린다(stopReason=max_tokens).
            config["maxTokens"] = max(int(config.get("maxTokens", 0)), COMPAT_MIN_MAX_TOKENS)
            kwargs = {**kwargs, "inferenceConfig": config}
        started = time.perf_counter()
        response = self._client.converse(**kwargs)  # type: ignore[attr-defined]
        elapsed = (time.perf_counter() - started) * 1000
        usage = response.get("usage") if isinstance(response, Mapping) else None
        usage = usage if isinstance(usage, Mapping) else {}
        self.calls.append(
            Call(
                latency_ms=elapsed,
                input_tokens=_int_or_none(usage.get("inputTokens")),
                output_tokens=_int_or_none(usage.get("outputTokens")),
            )
        )
        if self._compat:
            response = _without_reasoning(response)
        return response


def _without_reasoning(response: Mapping[str, object]) -> Mapping[str, object]:
    """Drop `reasoningContent` blocks; the adapter accepts exactly one text block."""
    try:
        content = response["output"]["message"]["content"]  # type: ignore[index]
    except (KeyError, TypeError):
        return response
    kept = [block for block in content if "reasoningContent" not in block]
    return {**response, "output": {"message": {"content": kept}}}


def _int_or_none(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


@dataclass(slots=True)
class Run:
    status: str | None
    evidence: tuple[str, ...] = ()
    error: str | None = None
    latency_ms: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(slots=True)
class CaseResult:
    case_id: str
    kind: str
    rule_id: str
    expected_status: str
    expected_file: str
    runs: list[Run] = field(default_factory=list)


class ModelUnavailableError(RuntimeError):
    """The model cannot be called at all (access, region, or API shape)."""


def _service_error(error: Exception) -> str | None:
    response = getattr(error, "response", None)
    if isinstance(response, Mapping):
        code = response.get("Error", {}).get("Code")
        return str(code) if code else type(error).__name__
    return None


def measure_model(
    cases: Sequence[ComparisonCase],
    *,
    profile: ModelProfile,
    client_factory: Callable[[], object],
    context_for: Callable[[ComparisonCase], PolicyContext],
    repetitions: int,
    compat: bool = False,
) -> list[CaseResult]:
    results: list[CaseResult] = []
    for index, case in enumerate(cases):
        result = CaseResult(
            case_id=case.case_id,
            kind=case.kind,
            rule_id=case.rule.rule_id,
            expected_status=case.expected_status.value,
            expected_file=case.expected_file,
        )
        for _ in range(repetitions):
            client = RecordingClient(client_factory(), compat=compat)
            evaluator = BedrockStructuredEvaluator(
                client=client,  # type: ignore[arg-type]
                perspective=EvaluationPerspective.IAC,
                resource_document=case.resource_document,
                evidence_references=case.evidence_references,
                # 재시도 없이 잰다: 계약 위반 빈도가 관측치다(measure_score_consistency와 같다).
                attempts=1,
            )
            try:
                evaluation = evaluator.evaluate(
                    resource_id=case.resource_id,
                    rule=case.rule,
                    context=context_for(case),
                    model_profile=profile,
                )
                run = Run(
                    status=evaluation.status.value,
                    evidence=tuple(sorted(evaluation.evidence_references)),
                )
            except (BedrockEvaluationError, ValueError, TypeError) as error:
                run = Run(status=None, error=f"{type(error).__name__}: {error}"[:300])
            except Exception as error:  # botocore ClientError 등 서비스 오류
                code = _service_error(error)
                if code is None:
                    raise
                if index == 0 and not result.runs:
                    raise ModelUnavailableError(f"{code}: {error}"[:300]) from error
                run = Run(status=None, error=f"service:{code}")
            if client.calls:
                call = client.calls[-1]
                run.latency_ms = round(call.latency_ms, 1)
                run.input_tokens = call.input_tokens
                run.output_tokens = call.output_tokens
            result.runs.append(run)
        results.append(result)
    return results


def _percentile(values: Sequence[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return round(ordered[position], 1)


def summarize_model(model_id: str, results: Sequence[CaseResult]) -> dict[str, object]:
    runs = [run for result in results for run in result.runs]
    judged = [(result, run) for result in results for run in result.runs if run.status is not None]
    correct = sum(1 for result, run in judged if run.status == result.expected_status)
    false_negative = sum(
        1 for result, run in judged if result.expected_status == "FAIL" and run.status == "PASS"
    )
    false_positive = sum(
        1 for result, run in judged if result.expected_status == "PASS" and run.status == "FAIL"
    )
    contract_errors = sum(1 for run in runs if run.error and not run.error.startswith("service:"))
    service_errors = sum(1 for run in runs if run.error and run.error.startswith("service:"))
    cited = sum(1 for result, run in judged if f"terraform:{result.expected_file}" in run.evidence)
    agreements = []
    for result in results:
        outcomes = [run.status or "ERROR" for run in result.runs]
        if outcomes:
            mode = max(set(outcomes), key=outcomes.count)
            agreements.append(outcomes.count(mode) / len(outcomes))
    cases_wrong = sorted(
        {
            result.case_id
            for result in results
            for run in result.runs
            if run.status != result.expected_status
        }
    )
    latencies = [run.latency_ms for run in runs if run.latency_ms is not None]
    inputs = [run.input_tokens for run in runs if run.input_tokens is not None]
    outputs = [run.output_tokens for run in runs if run.output_tokens is not None]
    return {
        "model_id": model_id,
        "runs": len(runs),
        "status_accuracy": round(correct / len(runs), 4) if runs else None,
        "false_negative_runs": false_negative,
        "false_positive_runs": false_positive,
        "contract_error_runs": contract_errors,
        "service_error_runs": service_errors,
        "same_case_agreement": round(statistics.fmean(agreements), 4) if agreements else None,
        "expected_file_cited": round(cited / len(judged), 4) if judged else None,
        "latency_ms_p50": _percentile(latencies, 0.5),
        "latency_ms_p90": _percentile(latencies, 0.9),
        "input_tokens_median": statistics.median(inputs) if inputs else None,
        "output_tokens_median": statistics.median(outputs) if outputs else None,
        "cases_not_always_correct": cases_wrong,
    }


def contract_error_samples(results: Sequence[CaseResult], limit: int = 5) -> list[str]:
    seen: list[str] = []
    for result in results:
        for run in result.runs:
            if run.error and run.error not in seen:
                seen.append(run.error)
    return seen[:limit]


def render_markdown(summary: Mapping[str, object]) -> str:
    lines = [
        "# Assessment 모델 비교 (IAC, ISMS-P 자동 판정 Rule)",
        "",
        f"- prompt_version: `{summary['prompt_version']}`",
        f"- rubric_version: `{summary['rubric_version']}`",
        f"- cases: {summary['case_count']} (PASS 기대 {summary['expected_pass']}, "
        f"FAIL 기대 {summary['expected_fail']}), repetitions: {summary['repetitions']}",
        f"- dry_run: {summary['dry_run']}",
        "",
        "| 모델 | 정확도 | FN | FP | 계약 위반 | 서비스 오류 | 반복 일치 | 기대 파일 인용 "
        "| p50 ms | p90 ms | 입력 토큰 | 출력 토큰 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for model in summary["models"]:  # type: ignore[union-attr]
        if "unavailable" in model:
            lines.append(
                f"| `{model['model_id']}` | 호출 불가: {model['unavailable']} |" + " |" * 10
            )
            continue
        marker = " (compat)" if model.get("compat") else ""
        lines.append(
            "| `{model_id}`{marker} | {status_accuracy} | {false_negative_runs} | {false_positive_runs} "
            "| {contract_error_runs} | {service_error_runs} | {same_case_agreement} "
            "| {expected_file_cited} | {latency_ms_p50} | {latency_ms_p90} "
            "| {input_tokens_median} | {output_tokens_median} |".format(marker=marker, **model)
        )
    lines.append("")
    for model in summary["models"]:  # type: ignore[union-attr]
        wrong = model.get("cases_not_always_correct")
        samples = model.get("error_samples")
        if wrong or samples:
            lines.append(f"## `{model['model_id']}`")
            lines.append("")
            if wrong:
                lines.append("항상 맞지는 않은 Case: " + ", ".join(f"`{c}`" for c in wrong))
            if samples:
                lines.append("")
                lines.append("오류 예:")
                lines.extend(f"- {sample}" for sample in samples)
            lines.append("")
    return "\n".join(lines) + "\n"


class DryRunClient:
    """Answers with the expected status so the plumbing can be checked offline."""

    def __init__(self, expected: Mapping[tuple[str, str], tuple[str, str]]) -> None:
        self._expected = expected

    def converse(self, **kwargs: object) -> Mapping[str, object]:
        body = json.loads(kwargs["messages"][0]["content"][0]["text"])  # type: ignore[index]
        key = (body["rule"]["rule_id"], _document_key(body))
        status, evidence = self._expected[key]
        text = json.dumps(
            {
                "status": status,
                "score": 100 if status == "PASS" else 0,
                "rationale": "dry run",
                "evidence_references": [evidence],
            }
        )
        return {
            "output": {"message": {"content": [{"text": text}]}},
            "usage": {
                "inputTokens": len(kwargs["messages"][0]["content"][0]["text"]) // 4,  # type: ignore[index]
                "outputTokens": 40,
            },
        }


def _document_key(body: Mapping[str, object]) -> str:
    text = json.dumps(body, sort_keys=True)
    return str(hash(text.split('"rule"')[0]))


def load_profile(path: Path) -> ModelProfile:
    data = json.loads(path.read_text(encoding="utf-8"))
    profile = ModelProfile(
        model_profile_id=data["model_profile_id"],
        role=ModelProfileRole(data["role"]),
        region=data["region"],
        model_id=data["model_id"],
        prompt_version=data["prompt_version"],
        rubric_version=data["rubric_version"],
        golden_dataset_version=data["golden_dataset_version"],
    )
    if profile.role is not ModelProfileRole.ASSESSMENT:
        raise SystemExit("profile is not an ASSESSMENT profile")
    return profile


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--model", action="append", default=None, help="model id (repeatable)")
    parser.add_argument("--repetitions", type=int, default=5)
    parser.add_argument("--profile", type=Path, default=PROFILE_PATH)
    parser.add_argument("--baseline", type=Path, default=BASELINE_PATH)
    parser.add_argument("--only", nargs="*", default=None, help="case ids to run")
    parser.add_argument(
        "--compat",
        action="append",
        default=[],
        help="model id to call without temperature and with reasoning blocks dropped "
        "(reasoning models; adoption needs the same adapter change; repeatable)",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--markdown", type=Path, default=None)
    args = parser.parse_args(argv)
    if args.repetitions < 1:
        raise SystemExit("repetitions must be at least 1")

    base_profile = load_profile(args.profile)
    registry = load_rule_registry(args.baseline)
    rules = {rule.rule_id: rule for rule in registry.rules}
    policy_profile = registry.profiles[0]
    cases = builtin_cases(rules)
    if args.only:
        wanted = set(args.only)
        cases = tuple(case for case in cases if case.case_id in wanted)

    def context_for(case: ComparisonCase) -> PolicyContext:
        return PolicyContext(
            policy_profile_id=policy_profile.policy_profile_id,
            policy_profile_version=policy_profile.version,
            phase=AssessmentPhase.INITIAL,
            resource_type=case.rule.resource_types[0],
            rules=(case.rule,),
        )

    model_ids = args.model or [base_profile.model_id]
    if args.dry_run:
        expected = {}
        for case in cases:
            body = _probe_body(case, context_for(case), base_profile)
            expected[(case.rule.rule_id, _document_key(body))] = (
                case.expected_status.value,
                f"terraform:{case.expected_file}",
            )
        shared: object = DryRunClient(expected)
    else:
        import boto3
        from botocore.config import Config

        shared = boto3.client(
            "bedrock-runtime",
            region_name=base_profile.region,
            config=Config(
                retries={"max_attempts": 10, "mode": "adaptive"},
                read_timeout=120,
            ),
        )

    models: list[dict[str, object]] = []
    raw: dict[str, list[dict[str, object]]] = {}
    for model_id in model_ids:
        profile = dataclasses.replace(
            base_profile,
            model_id=model_id,
            model_profile_id=f"assessment-candidate-{_slug(model_id)}",
        )
        print(f"[{model_id}] {len(cases)} cases x {args.repetitions}", file=sys.stderr)
        try:
            results = measure_model(
                cases,
                profile=profile,
                client_factory=lambda: shared,
                context_for=context_for,
                repetitions=args.repetitions,
                compat=model_id in args.compat,
            )
        except ModelUnavailableError as error:
            models.append({"model_id": model_id, "unavailable": str(error)})
            continue
        entry = summarize_model(model_id, results)
        entry["compat"] = model_id in args.compat
        entry["error_samples"] = contract_error_samples(results)
        models.append(entry)
        raw[model_id] = [dataclasses.asdict(result) for result in results]

    summary = {
        "prompt_version": base_profile.prompt_version,
        "rubric_version": base_profile.rubric_version,
        "policy_profile": f"{policy_profile.policy_profile_id}@{policy_profile.version}",
        "inference_config": {"temperature": 0, "maxTokens": 1024},
        "repetitions": args.repetitions,
        "dry_run": args.dry_run,
        "case_count": len(cases),
        "expected_pass": sum(1 for case in cases if case.expected_status is EvaluationStatus.PASS),
        "expected_fail": sum(1 for case in cases if case.expected_status is EvaluationStatus.FAIL),
        "models": models,
        "results": raw,
    }
    if args.output is not None:
        args.output.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", "utf-8")
    markdown = render_markdown(summary)
    if args.markdown is not None:
        args.markdown.write_text(markdown, encoding="utf-8")
    print(markdown)
    return 0


def _probe_body(
    case: ComparisonCase, context: PolicyContext, profile: ModelProfile
) -> Mapping[str, object]:
    """Capture the request body the evaluator would send for this case (dry run keying)."""
    captured: dict[str, object] = {}

    class _Capture:
        def converse(self, **kwargs: object) -> Mapping[str, object]:
            captured.update(json.loads(kwargs["messages"][0]["content"][0]["text"]))  # type: ignore[index]
            raise BedrockEvaluationError("probe")

    try:
        BedrockStructuredEvaluator(
            client=_Capture(),  # type: ignore[arg-type]
            perspective=EvaluationPerspective.IAC,
            resource_document=case.resource_document,
            evidence_references=case.evidence_references,
            attempts=1,
        ).evaluate(
            resource_id=case.resource_id, rule=case.rule, context=context, model_profile=profile
        )
    except BedrockEvaluationError:
        pass
    return captured


def _slug(model_id: str) -> str:
    return "".join(char if char.isalnum() else "-" for char in model_id).strip("-")[:60]


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
