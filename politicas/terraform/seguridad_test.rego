package main

import rego.v1

test_ingress_publico_se_rechaza if {
	count(deny) > 0 with input as {"resource": {"google_cloud_run_v2_service": {"x": {
		"ingress": "INGRESS_TRAFFIC_ALL", "template": {"scaling": {"max_instance_count": 5}},
	}}}}
}

test_ingress_interno_pasa if {
	count(deny) == 0 with input as {"resource": {"google_cloud_run_v2_service": {"x": {
		"ingress": "INGRESS_TRAFFIC_INTERNAL_ONLY", "template": {"scaling": {"max_instance_count": 5}},
	}}}}
}

test_latest_se_rechaza if {
	count(deny) > 0 with input as {"locals": {"img": "us-east1-docker.pkg.dev/p/funciones/app:latest"}}
}

test_all_users_se_rechaza if {
	count(deny) > 0 with input as {"resource": {"google_cloud_run_v2_service_iam_member": {"x": {"member": "allUsers"}}}}
}

test_owner_se_rechaza if {
	count(deny) > 0 with input as {"resource": {"google_project_iam_member": {"x": {"role": "roles/owner"}}}}
}

test_secreto_con_valor_se_rechaza if {
	count(deny) > 0 with input as {"resource": {"google_secret_manager_secret_version": {"x": {"secret_data": "abc"}}}}
}

test_falla_simulada_en_terraform_se_rechaza if {
	count(deny) > 0 with input as {"module": {"fn": {"env": {"FALLA_SIMULADA": "error:0.5"}}}}
}

test_wif_sin_condicion_se_rechaza if {
	count(deny) > 0 with input as {"resource": {"google_iam_workload_identity_pool_provider": {"x": {"display_name": "gh"}}}}
}
