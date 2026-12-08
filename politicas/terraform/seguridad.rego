# Políticas como código (Entrega 3). Se evalúan con conftest sobre los .tf del
# repositorio (parser hcl2) en cada push y en cada pull request; una sola
# violación hace fallar el pipeline antes de construir o desplegar nada.
package main

import rego.v1

recursos(tipo) := object.get(object.get(input, "resource", {}), tipo, {})

ruta(path) := json.marshal(path)

# 1. Ningún servicio de Cloud Run expuesto a internet: el ingress debe ser interno.
deny contains msg if {
	some nombre, s in recursos("google_cloud_run_v2_service")
	s.ingress == "INGRESS_TRAFFIC_ALL"
	msg := sprintf("Cloud Run '%s' con ingress público (INGRESS_TRAFFIC_ALL)", [nombre])
}

deny contains msg if {
	some nombre, m in object.get(input, "module", {})
	m.ingress == "INGRESS_TRAFFIC_ALL"
	msg := sprintf("Módulo '%s' pide ingress público (INGRESS_TRAFFIC_ALL)", [nombre])
}

deny contains msg if {
	v := object.get(object.get(input, "variable", {}), "ingress", {})
	v["default"] == "INGRESS_TRAFFIC_ALL"
	msg := "La variable 'ingress' no puede tener INGRESS_TRAFFIC_ALL por defecto"
}

# 2. Imágenes inmutables: nunca el tag 'latest'.
deny contains msg if {
	walk(input, [path, valor])
	is_string(valor)
	regex.match(`[a-z0-9.-]+/[^\s"]+:latest\b`, valor)
	msg := sprintf("Imagen con tag 'latest' en %v", [ruta(path)])
}

# 3. Nada público en IAM.
deny contains msg if {
	walk(input, [path, valor])
	is_string(valor)
	valor in {"allUsers", "allAuthenticatedUsers"}
	msg := sprintf("Miembro IAM público '%s' en %v", [valor, ruta(path)])
}

# 4. Mínimo privilegio: sin roles básicos (owner/editor) en ningún binding.
deny contains msg if {
	walk(input, [path, valor])
	is_string(valor)
	valor in {"roles/owner", "roles/editor"}
	msg := sprintf("Rol básico '%s' en %v: usar un rol predefinido acotado", [valor, ruta(path)])
}

# 5. Cloud SQL sin IP pública.
deny contains msg if {
	some nombre, i in recursos("google_sql_database_instance")
	i.settings.ip_configuration.ipv4_enabled == true
	msg := sprintf("Cloud SQL '%s' con IP pública", [nombre])
}

# 6. Secretos: Terraform crea el contenedor, nunca el valor.
deny contains msg if {
	some nombre, v in recursos("google_secret_manager_secret_version")
	v.secret_data
	msg := sprintf("Versión de secreto '%s' con el valor en Terraform (queda en el state)", [nombre])
}

# 7. La inyección de fallas del canary solo la usa el pipeline, nunca la infraestructura.
deny contains msg if {
	walk(input, [path, valor])
	is_string(valor)
	contains(valor, "FALLA_SIMULADA")
	msg := sprintf("FALLA_SIMULADA declarada en Terraform (%v)", [ruta(path)])
}

deny contains msg if {
	walk(input, [path, valor])
	is_object(valor)
	some k, _ in valor
	k == "FALLA_SIMULADA"
	msg := sprintf("FALLA_SIMULADA declarada en Terraform (%v)", [ruta(path)])
}

# 8. WIF: el proveedor OIDC debe restringir qué repositorio puede autenticarse.
deny contains msg if {
	some nombre, p in recursos("google_iam_workload_identity_pool_provider")
	not p.attribute_condition
	msg := sprintf("Proveedor WIF '%s' sin attribute_condition (cualquier repo podría usarlo)", [nombre])
}

# 9. Cloud Run con techo de instancias (protege Cloud SQL y el costo: denial of wallet).
deny contains msg if {
	some nombre, s in recursos("google_cloud_run_v2_service")
	not s.template.scaling.max_instance_count
	msg := sprintf("Cloud Run '%s' sin max_instance_count", [nombre])
}
