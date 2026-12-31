resource "random_password" "control_token" {
  length  = 40
  special = false
}

locals {
  cloud_config = jsonencode({
    app_control           = "http://${local.ips.app}:9000"
    redis_control         = "http://${local.ips.redis}:9000"
    control_token         = random_password.control_token.result
    storages              = local.storages
    memorystore_instances = local.memorystore_instances
  })
  common_metadata = {
    block-project-ssh-keys = "TRUE"
    hb-run-id              = var.run_id
    hb-bucket              = google_storage_bucket.bench.name
    hb-source-kind         = var.source_kind
    hb-source-commit       = var.source_commit
    hb-source-dirty        = tostring(var.source_dirty)
    hb-app-ip              = local.ips.app
    hb-redis-ip            = local.ips.redis
    hb-load-ip             = local.ips.load
    hb-memorystore-ca      = local.memorystore_ca
    hb-control-token       = random_password.control_token.result
  }
  vms = {
    app = {
      account = google_service_account.node.email
      script  = "app.sh"
    }
    redis = {
      account = google_service_account.node.email
      script  = "redis.sh"
    }
    load = {
      account = google_service_account.load.email
      script  = "load.sh"
    }
  }
}

resource "google_compute_resource_policy" "together" {
  name   = local.name
  region = var.region
  group_placement_policy {
    collocation = "COLLOCATED"
    vm_count    = length(local.vms)
  }
}

resource "google_compute_instance" "bench" {
  for_each          = local.vms
  name              = "${local.name}-${each.key}"
  machine_type      = var.machine_type
  zone              = var.zone
  tags              = ["${local.name}-${each.key}"]
  labels            = local.labels
  resource_policies = [google_compute_resource_policy.together.id]

  boot_disk {
    initialize_params {
      image = var.image
      size  = 30
      type  = "pd-balanced"
    }
  }

  network_interface {
    subnetwork = google_compute_subnetwork.bench.id
    network_ip = local.ips[each.key]
  }

  service_account {
    email  = each.value.account
    scopes = ["cloud-platform"]
  }

  scheduling {
    provisioning_model          = "STANDARD"
    automatic_restart           = false
    on_host_maintenance         = "TERMINATE"
    instance_termination_action = "DELETE"
    max_run_duration {
      seconds = var.max_run_hours * 3600
    }
  }

  metadata = merge(local.common_metadata, {
    hb-role              = each.key
    hb-orchestrator-args = each.key == "load" ? var.orchestrator_args : ""
    hb-cloud-config      = each.key == "load" ? local.cloud_config : ""
    startup-script       = join("\n", [file("${path.module}/scripts/common.sh"), file("${path.module}/scripts/${each.value.script}")])
  })

  depends_on = [
    google_compute_router_nat.bench,
    google_storage_bucket_iam_member.load_writes_the_bucket,
    google_storage_bucket_iam_member.nodes_read_the_bucket,
  ]
}
