from codemesh.organization import OrganizationService


def test_organization_service_returns_h0_to_l6_blueprint() -> None:
    service = OrganizationService()

    blueprint = service.get_blueprint()

    assert blueprint.artifact_type == "organization_blueprint"
    assert blueprint.identity == "CodeMesh Builder"
    assert [layer.layer_id for layer in blueprint.layers] == [
        "H0",
        "L1",
        "L2",
        "L3",
        "L4",
        "L5",
        "L6",
    ]
    assert blueprint.human_approval_artifacts == (
        "product_document",
        "architecture_document",
    )
    assert any(
        "Layer-fit language selection" in principle
        for principle in blueprint.engineering_principles
    )
    assert any(
        "TypeScript/JavaScript" in rule for rule in blueprint.language_selection_ladder
    )
    architecture_layer = next(layer for layer in blueprint.layers if layer.layer_id == "L3")
    assert any(
        role.role_id == "open_source_leverage_analyst"
        for role in architecture_layer.roles
    )
    assert any("L1 strategic intent roles" in gap for gap in blueprint.current_gaps)
    assert not any("T9 is still unfinished" in gap for gap in blueprint.current_gaps)
    assert not any(
        "not yet wired into live architecture convergence" in gap
        for gap in blueprint.current_gaps
    )
    delivery_layer = next(layer for layer in blueprint.layers if layer.layer_id == "L6")
    assert any("T9-E real-AI mission run proved" in note for note in delivery_layer.runtime_notes)


def test_organization_service_role_contracts_keep_single_primary_artifact() -> None:
    service = OrganizationService()

    blueprint = service.get_blueprint()
    seen_role_ids: set[str] = set()
    for layer in blueprint.layers:
        for role in layer.roles:
            assert role.primary_artifact
            assert role.role_id not in seen_role_ids
            seen_role_ids.add(role.role_id)
            assert role.system_prompt_template
            assert role.allowed_inputs
            assert role.forbidden_behaviors
            assert "Engineering constitution" in role.system_prompt_template
            assert "Output discipline" in role.system_prompt_template
