"""Tests de planes de tratamiento: recálculo de total_estimated e items inválidos."""


async def test_create_treatment_plan_computes_total(
    client, auth_headers, seeded_patient, seeded_dentist, seeded_treatment
):
    response = await client.post(
        "/treatment-plans",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "title": "Plan inicial",
            "items": [
                {"treatment_id": str(seeded_treatment["_id"]), "quantity": 2, "unit_price": 80.0},
            ],
        },
        headers=auth_headers,
    )
    assert response.status_code == 201
    body = response.json()
    assert body["total_estimated"] == 160.0
    assert body["status"] == "proposed"


async def test_create_treatment_plan_with_invalid_treatment_id_returns_404_not_500(
    client, auth_headers, seeded_patient, seeded_dentist
):
    response = await client.post(
        "/treatment-plans",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "title": "Plan inválido",
            "items": [
                {"treatment_id": "000000000000000000000000", "quantity": 1, "unit_price": 10.0},
            ],
        },
        headers=auth_headers,
    )
    assert response.status_code == 404
    assert response.status_code < 500


async def test_create_treatment_plan_with_malformed_treatment_id_returns_404(
    client, auth_headers, seeded_patient, seeded_dentist
):
    response = await client.post(
        "/treatment-plans",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "title": "Plan inválido",
            "items": [
                {"treatment_id": "not-an-object-id", "quantity": 1, "unit_price": 10.0},
            ],
        },
        headers=auth_headers,
    )
    assert response.status_code == 404


async def test_update_treatment_plan_items_recalculates_total(
    client, auth_headers, seeded_patient, seeded_dentist, seeded_treatment, db
):
    create = await client.post(
        "/treatment-plans",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "title": "Plan a editar",
            "items": [{"treatment_id": str(seeded_treatment["_id"]), "quantity": 1, "unit_price": 80.0}],
        },
        headers=auth_headers,
    )
    plan_id = create.json()["id"]
    assert create.json()["total_estimated"] == 80.0

    response = await client.put(
        f"/treatment-plans/{plan_id}",
        json={
            "items": [
                {"treatment_id": str(seeded_treatment["_id"]), "quantity": 3, "unit_price": 80.0},
            ]
        },
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert response.json()["total_estimated"] == 240.0


async def test_update_treatment_plan_with_invalid_item_returns_404(
    client, auth_headers, seeded_patient, seeded_dentist, seeded_treatment
):
    create = await client.post(
        "/treatment-plans",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "title": "Plan",
            "items": [{"treatment_id": str(seeded_treatment["_id"]), "quantity": 1, "unit_price": 80.0}],
        },
        headers=auth_headers,
    )
    plan_id = create.json()["id"]

    response = await client.put(
        f"/treatment-plans/{plan_id}",
        json={"items": [{"treatment_id": "000000000000000000000000", "quantity": 1, "unit_price": 10.0}]},
        headers=auth_headers,
    )
    assert response.status_code == 404


async def test_get_treatment_plan_not_found_returns_404(client, auth_headers):
    response = await client.get("/treatment-plans/000000000000000000000000", headers=auth_headers)
    assert response.status_code == 404


async def test_update_treatment_plan_with_no_fields_returns_400(
    client, auth_headers, seeded_patient, seeded_dentist, seeded_treatment
):
    create = await client.post(
        "/treatment-plans",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "title": "Plan",
            "items": [],
        },
        headers=auth_headers,
    )
    plan_id = create.json()["id"]

    response = await client.put(f"/treatment-plans/{plan_id}", json={}, headers=auth_headers)
    assert response.status_code == 400


async def test_list_treatment_plans_filters_by_patient_dentist_and_status(
    client, auth_headers, seeded_patient, seeded_dentist, seeded_treatment
):
    await client.post(
        "/treatment-plans",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "title": "Plan",
            "items": [],
        },
        headers=auth_headers,
    )

    response = await client.get(
        "/treatment-plans",
        params={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "status": "proposed",
        },
        headers=auth_headers,
    )
    assert response.status_code == 200
    assert len(response.json()) == 1


async def test_delete_treatment_plan(client, auth_headers, seeded_patient, seeded_dentist):
    create = await client.post(
        "/treatment-plans",
        json={
            "patient_id": str(seeded_patient["_id"]),
            "dentist_id": str(seeded_dentist["_id"]),
            "title": "Plan",
            "items": [],
        },
        headers=auth_headers,
    )
    plan_id = create.json()["id"]

    response = await client.delete(f"/treatment-plans/{plan_id}", headers=auth_headers)
    assert response.status_code == 204

    follow_up = await client.get(f"/treatment-plans/{plan_id}", headers=auth_headers)
    assert follow_up.status_code == 404
