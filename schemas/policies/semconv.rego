package after_resolution

import rego.v1

required_multicloud_keys := {
    "k8s.cluster.name",
    "cloud.provider",
    "deployment.environment.name",
}

deprecated_attributes := {
    "http.method",
    "db.system",
}

# 1. Enforce mandatory multi-cloud anti-collision keys on every entity, span, and metric group
deny contains violation if {
    some group in input.groups
    group.type in {"entity", "span", "metric", "event"}
    attr_names := {attr.name | some attr in group.attributes}
    some req_key in required_multicloud_keys
    not req_key in attr_names
    violation := sprintf("Group '%s' (type: %s) is missing mandatory anti-collision key '%s'", [group.id, group.type, req_key])
}

# 2. Reject deprecated pre-v1.45.0 attribute names
deny contains violation if {
    some group in input.groups
    some attr in group.attributes
    attr.name in deprecated_attributes
    violation := sprintf("Group '%s' uses deprecated pre-v1.45.0 attribute '%s'", [group.id, attr.name])
}

# 3. Validate metric units are present and non-empty
deny contains violation if {
    some group in input.groups
    group.type == "metric"
    not group.unit
    violation := sprintf("Metric '%s' must define a non-empty unit", [group.id])
}
