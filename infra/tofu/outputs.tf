output "database_endpoint" {
  description = "Postgres endpoint."
  value       = aws_db_instance.main.endpoint
}

output "redis_endpoint" {
  description = "Redis primary endpoint."
  value       = aws_elasticache_replication_group.main.primary_endpoint_address
}

output "assets_bucket" {
  description = "Bucket holding submitted assets."
  value       = aws_s3_bucket.assets.id
}

output "vpc_id" {
  value = module.vpc.vpc_id
}
