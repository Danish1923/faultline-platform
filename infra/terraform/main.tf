terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

variable "region" {
  type    = string
  default = "us-east-1"
}

provider "aws" {
  region = var.region
}

# Registry only. Applying creates a billable AWS resource.
resource "aws_ecr_repository" "images" {
  for_each             = toset(["faultline-api", "faultline-console"])
  name                 = each.value
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
  encryption_configuration {
    encryption_type = "AES256"
  }
}

output "repositories" {
  value = { for name, repo in aws_ecr_repository.images : name => repo.repository_url }
}
