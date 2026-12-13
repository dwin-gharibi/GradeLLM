variable "environment" {
  description = "Deployment environment; production gets multi-AZ, longer backups and deletion protection."
  type        = string
  validation {
    condition     = contains(["development", "staging", "production"], var.environment)
    error_message = "environment must be development, staging or production."
  }
}

variable "region" {
  description = "AWS region. Choose one that satisfies the tenants' data-residency requirements."
  type        = string
  default     = "eu-west-1"
}

variable "vpc_cidr" {
  type    = string
  default = "10.42.0.0/16"
}

variable "availability_zones" {
  type    = list(string)
  default = ["eu-west-1a", "eu-west-1b", "eu-west-1c"]
}

variable "private_subnet_cidrs" {
  type    = list(string)
  default = ["10.42.1.0/24", "10.42.2.0/24", "10.42.3.0/24"]
}

variable "public_subnet_cidrs" {
  type    = list(string)
  default = ["10.42.101.0/24", "10.42.102.0/24", "10.42.103.0/24"]
}

variable "database_subnet_cidrs" {
  type    = list(string)
  default = ["10.42.201.0/24", "10.42.202.0/24", "10.42.203.0/24"]
}

variable "postgres_version" {
  type    = string
  default = "16.4"
}

variable "database_instance_class" {
  type    = string
  default = "db.t4g.medium"
}

variable "database_storage_gb" {
  description = "Initial storage. Evidence rows dominate growth: budget roughly 50 KB per run."
  type        = number
  default     = 100
}

variable "redis_version" {
  type    = string
  default = "7.1"
}

variable "redis_node_type" {
  type    = string
  default = "cache.t4g.small"
}

variable "asset_retention_days" {
  description = "How long submitted assets are kept. Must satisfy both the appeals window and the institution's data-retention policy."
  type        = number
  default     = 730
}

variable "kubernetes_namespace" {
  type    = string
  default = "gradellm"
}
