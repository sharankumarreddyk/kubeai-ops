################################################################################
# RDS Module Outputs
################################################################################

################################################################################
# Instance Outputs
################################################################################

output "db_instance_id" {
  description = "The RDS instance ID"
  value       = aws_db_instance.main.id
}

output "db_instance_identifier" {
  description = "The RDS instance identifier"
  value       = aws_db_instance.main.identifier
}

output "db_instance_arn" {
  description = "The ARN of the RDS instance"
  value       = aws_db_instance.main.arn
}

output "db_instance_endpoint" {
  description = "The connection endpoint for the RDS instance"
  value       = aws_db_instance.main.endpoint
}

output "db_instance_address" {
  description = "The hostname of the RDS instance"
  value       = aws_db_instance.main.address
}

output "db_instance_port" {
  description = "The port on which the database accepts connections"
  value       = aws_db_instance.main.port
}

output "db_instance_name" {
  description = "The name of the database"
  value       = aws_db_instance.main.db_name
}

output "db_instance_username" {
  description = "The master username for the database"
  value       = aws_db_instance.main.username
  sensitive   = true
}

output "db_instance_resource_id" {
  description = "The RDS resource ID"
  value       = aws_db_instance.main.resource_id
}

output "db_instance_status" {
  description = "The status of the RDS instance"
  value       = aws_db_instance.main.status
}

output "db_instance_availability_zone" {
  description = "The availability zone of the RDS instance"
  value       = aws_db_instance.main.availability_zone
}

output "db_instance_multi_az" {
  description = "Whether the RDS instance is multi-AZ"
  value       = aws_db_instance.main.multi_az
}

output "db_instance_engine_version_actual" {
  description = "The actual engine version of the RDS instance"
  value       = aws_db_instance.main.engine_version_actual
}

################################################################################
# Subnet Group Outputs
################################################################################

output "db_subnet_group_id" {
  description = "The ID of the DB subnet group"
  value       = aws_db_subnet_group.main.id
}

output "db_subnet_group_name" {
  description = "The name of the DB subnet group"
  value       = aws_db_subnet_group.main.name
}

output "db_subnet_group_arn" {
  description = "The ARN of the DB subnet group"
  value       = aws_db_subnet_group.main.arn
}

################################################################################
# Security Group Outputs
################################################################################

output "db_security_group_id" {
  description = "The ID of the security group"
  value       = aws_security_group.rds.id
}

output "db_security_group_arn" {
  description = "The ARN of the security group"
  value       = aws_security_group.rds.arn
}

output "db_security_group_name" {
  description = "The name of the security group"
  value       = aws_security_group.rds.name
}

################################################################################
# Parameter Group Outputs
################################################################################

output "db_parameter_group_id" {
  description = "The ID of the DB parameter group"
  value       = aws_db_parameter_group.main.id
}

output "db_parameter_group_name" {
  description = "The name of the DB parameter group"
  value       = aws_db_parameter_group.main.name
}

output "db_parameter_group_arn" {
  description = "The ARN of the DB parameter group"
  value       = aws_db_parameter_group.main.arn
}

################################################################################
# Option Group Outputs
################################################################################

output "db_option_group_id" {
  description = "The ID of the DB option group"
  value       = aws_db_option_group.main.id
}

output "db_option_group_name" {
  description = "The name of the DB option group"
  value       = aws_db_option_group.main.name
}

output "db_option_group_arn" {
  description = "The ARN of the DB option group"
  value       = aws_db_option_group.main.arn
}

################################################################################
# Secrets Manager Outputs
################################################################################

output "db_secret_arn" {
  description = "The ARN of the Secrets Manager secret containing the database credentials"
  value       = aws_secretsmanager_secret.db_password.arn
}

output "db_secret_name" {
  description = "The name of the Secrets Manager secret containing the database credentials"
  value       = aws_secretsmanager_secret.db_password.name
}

################################################################################
# Monitoring Outputs
################################################################################

output "db_monitoring_role_arn" {
  description = "The ARN of the IAM role for Enhanced Monitoring"
  value       = var.monitoring_interval > 0 ? aws_iam_role.rds_monitoring[0].arn : null
}

output "db_cloudwatch_log_groups" {
  description = "List of CloudWatch log groups for the RDS instance"
  value       = [for log in var.enabled_cloudwatch_logs_exports : "/aws/rds/instance/${aws_db_instance.main.identifier}/${log}"]
}

################################################################################
# Connection String Outputs
################################################################################

output "db_connection_string" {
  description = "PostgreSQL connection string (without password)"
  value       = "postgresql://${aws_db_instance.main.username}@${aws_db_instance.main.endpoint}/${aws_db_instance.main.db_name}"
  sensitive   = true
}

output "db_jdbc_connection_string" {
  description = "JDBC connection string (without password)"
  value       = "jdbc:postgresql://${aws_db_instance.main.endpoint}/${aws_db_instance.main.db_name}"
}

################################################################################
# CloudWatch Alarm Outputs
################################################################################

output "cloudwatch_alarm_arns" {
  description = "Map of CloudWatch alarm ARNs"
  value = var.create_cloudwatch_alarms ? {
    cpu_utilization       = aws_cloudwatch_metric_alarm.cpu_utilization[0].arn
    freeable_memory       = aws_cloudwatch_metric_alarm.freeable_memory[0].arn
    database_connections  = aws_cloudwatch_metric_alarm.database_connections[0].arn
    free_storage_space    = aws_cloudwatch_metric_alarm.free_storage_space[0].arn
    read_latency          = aws_cloudwatch_metric_alarm.read_latency[0].arn
    write_latency         = aws_cloudwatch_metric_alarm.write_latency[0].arn
  } : {}
}
