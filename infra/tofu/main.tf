terraform {
  required_version = ">= 1.6"

  required_providers {
    aws        = { source = "hashicorp/aws", version = "~> 5.80" }
    kubernetes = { source = "hashicorp/kubernetes", version = "~> 2.35" }
    random     = { source = "hashicorp/random", version = "~> 3.6" }
  }

  backend "s3" {}
}

provider "aws" {
  region = var.region
  default_tags {
    tags = {
      Project     = "gradellm"
      Environment = var.environment
      ManagedBy   = "opentofu"
    }
  }
}

locals {
  name = "gradellm-${var.environment}"

  storage_encryption = "AES256"
}

module "vpc" {
  source  = "terraform-aws-modules/vpc/aws"
  version = "~> 5.16"

  name = local.name
  cidr = var.vpc_cidr

  azs              = var.availability_zones
  private_subnets  = var.private_subnet_cidrs
  public_subnets   = var.public_subnet_cidrs
  database_subnets = var.database_subnet_cidrs

  enable_nat_gateway           = true
  single_nat_gateway           = var.environment != "production"
  enable_dns_hostnames         = true
  create_database_subnet_group = true
}

resource "random_password" "database" {
  length  = 40
  special = false
}

resource "aws_db_instance" "main" {
  identifier     = local.name
  engine         = "postgres"
  engine_version = var.postgres_version
  instance_class = var.database_instance_class

  allocated_storage     = var.database_storage_gb
  max_allocated_storage = var.database_storage_gb * 4
  storage_encrypted     = true
  storage_type          = "gp3"

  db_name  = "gradellm"
  username = "gradellm"
  password = random_password.database.result

  db_subnet_group_name   = module.vpc.database_subnet_group_name
  vpc_security_group_ids = [aws_security_group.database.id]
  publicly_accessible    = false

  multi_az                = var.environment == "production"
  backup_retention_period = var.environment == "production" ? 30 : 7
  backup_window           = "03:00-04:00"
  maintenance_window      = "Mon:04:00-Mon:05:00"

  deletion_protection       = var.environment == "production"
  skip_final_snapshot       = var.environment != "production"
  final_snapshot_identifier = var.environment == "production" ? "${local.name}-final" : null

  performance_insights_enabled    = true
  enabled_cloudwatch_logs_exports = ["postgresql"]
}

resource "aws_security_group" "database" {
  name        = "${local.name}-database"
  description = "Postgres, reachable only from inside the VPC"
  vpc_id      = module.vpc.vpc_id

  ingress {
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = module.vpc.private_subnets_cidr_blocks
    description = "Postgres from the application subnets"
  }
}

resource "aws_elasticache_replication_group" "main" {
  replication_group_id = local.name
  description          = "Celery broker and cache for GradeLLM"

  engine         = "redis"
  engine_version = var.redis_version
  node_type      = var.redis_node_type
  port           = 6379

  num_cache_clusters         = var.environment == "production" ? 2 : 1
  automatic_failover_enabled = var.environment == "production"

  subnet_group_name  = aws_elasticache_subnet_group.main.name
  security_group_ids = [aws_security_group.redis.id]

  at_rest_encryption_enabled = true
  transit_encryption_enabled = true

  snapshot_retention_limit = var.environment == "production" ? 7 : 1
}

resource "aws_elasticache_subnet_group" "main" {
  name       = local.name
  subnet_ids = module.vpc.private_subnets
}

resource "aws_security_group" "redis" {
  name        = "${local.name}-redis"
  description = "Redis, reachable only from inside the VPC"
  vpc_id      = module.vpc.vpc_id

  ingress {
    from_port   = 6379
    to_port     = 6379
    protocol    = "tcp"
    cidr_blocks = module.vpc.private_subnets_cidr_blocks
    description = "Redis from the application subnets"
  }
}

resource "aws_s3_bucket" "assets" {
  bucket = "${local.name}-assets"
}

resource "aws_s3_bucket_versioning" "assets" {
  bucket = aws_s3_bucket.assets.id
  versioning_configuration { status = "Enabled" }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "assets" {
  bucket = aws_s3_bucket.assets.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = local.storage_encryption
    }
  }
}

resource "aws_s3_bucket_public_access_block" "assets" {
  bucket                  = aws_s3_bucket.assets.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "assets" {
  bucket = aws_s3_bucket.assets.id

  rule {
    id     = "retention"
    status = "Enabled"
    filter {}

    transition {
      days          = 90
      storage_class = "STANDARD_IA"
    }

    expiration {
      days = var.asset_retention_days
    }

    noncurrent_version_expiration {
      noncurrent_days = 30
    }
  }
}

resource "kubernetes_secret" "gradellm" {
  metadata {
    name      = "gradellm-secrets"
    namespace = var.kubernetes_namespace
  }

  data = {
    DJANGO_SECRET_KEY = random_password.django.result
    DATABASE_URL = format(
      "postgres://%s:%s@%s/%s?sslmode=require",
      aws_db_instance.main.username,
      random_password.database.result,
      aws_db_instance.main.endpoint,
      aws_db_instance.main.db_name,
    )
    CELERY_BROKER_URL = format(
      "rediss://%s:6379/0?ssl_cert_reqs=required",
      aws_elasticache_replication_group.main.primary_endpoint_address,
    )
    CELERY_RESULT_BACKEND = format(
      "rediss://%s:6379/1?ssl_cert_reqs=required",
      aws_elasticache_replication_group.main.primary_endpoint_address,
    )
    REDIS_URL = format(
      "rediss://%s:6379/2?ssl_cert_reqs=required",
      aws_elasticache_replication_group.main.primary_endpoint_address,
    )
    AWS_STORAGE_BUCKET_NAME = aws_s3_bucket.assets.id
    AWS_S3_REGION_NAME      = var.region
    ANTHROPIC_API_KEY       = ""
  }

  lifecycle {
    ignore_changes = [data["ANTHROPIC_API_KEY"], data["OPENROUTER_API_KEY"]]
  }

  type = "Opaque"
}

resource "random_password" "django" {
  length  = 64
  special = true
}
