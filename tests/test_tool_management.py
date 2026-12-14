from app import db
from app.models import Technician, ToolLoan


def test_book_out_return_and_book_again(authenticated_client):
    technician = Technician(name="Taylor")
    db.session.add(technician)
    db.session.commit()
    technician_id = technician.id

    dashboard = authenticated_client.get("/")
    assert b'href="/tools"' in dashboard.data
    page = authenticated_client.get("/tools")
    assert b'<option value="%d">Taylor</option>' % technician_id in page.data

    checkout = {"technician_id": technician_id, "tool_number": "  00-A  "}
    page = authenticated_client.post("/tools/checkout", data=checkout, follow_redirects=True)
    assert b"Tool 00-A booked out." in page.data
    loan = ToolLoan.query.one()
    loan_id = loan.id
    assert loan.technician_name == "Taylor"
    assert loan.checked_out_at is not None
    assert loan.returned_at is None

    checkout["tool_number"] = "00-a"
    page = authenticated_client.post("/tools/checkout", data=checkout, follow_redirects=True)
    assert b"already booked out" in page.data
    assert ToolLoan.query.count() == 1

    return_url = f"/tools/{loan_id}/return"
    page = authenticated_client.post(return_url, follow_redirects=True)
    assert b"Tool 00-A marked as returned." in page.data
    assert b"No tools are currently booked out." in page.data
    assert b'<td>00-A</td>' in page.data
    loan = db.session.get(ToolLoan, loan_id)
    returned_at = loan.returned_at
    assert returned_at >= loan.checked_out_at

    authenticated_client.post("/tools/checkout", data=checkout)
    assert ToolLoan.query.count() == 2
    authenticated_client.post(return_url)
    assert db.session.get(ToolLoan, loan_id).returned_at == returned_at
    assert ToolLoan.query.filter_by(returned_at=None).one().tool_number == "00-a"

    db.session.delete(db.session.get(Technician, technician_id))
    db.session.commit()
    assert b"<td>Taylor</td>" in authenticated_client.get("/tools").data


def test_checkout_requires_existing_technician_and_tool_number(authenticated_client):
    technician = Technician(name="Taylor")
    db.session.add(technician)
    db.session.commit()

    for checkout in (
        {"technician_id": technician.id, "tool_number": " "},
        {"technician_id": technician.id, "tool_number": "A" * 101},
        {"technician_id": technician.id + 1, "tool_number": "A"},
    ):
        page = authenticated_client.post("/tools/checkout", data=checkout, follow_redirects=True)
        assert b"Select a technician and enter a tool number" in page.data

    assert ToolLoan.query.count() == 0
