"""Stricter input rules: real email shapes, text fields that are text, boolean consents, a filter that rejects junk,
JSON for a wrong HTTP method, and a duplicate-ID message that never reveals which email an ID was registered with."""
import pytest
from django.test import Client

from events import services as s

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("email", ["a@b.cc", "s1@college.edu", "first.last+tag@mail.college.edu.pk", "ü@exämple.test", "o'neil@x.org"])
def test_real_looking_emails_are_accepted(rd, email):
    assert s.validate_registration(rd(1, email=email))["email"] == email.lower()


@pytest.mark.parametrize("email", ["a@b.c", "<script>@x.yz", "=cmd@x.yz", "+SUM@x.yz", "a@b..cc", "a b@x.yz", "@x.yz", "a@.yz", "a@b",
                                   "a" * 65 + "@x.yz", "a@-x.yz", "a@x-.yz"])
def test_odd_emails_are_refused(rd, email):
    with pytest.raises(s.ServiceError) as e:
        s.validate_registration(rd(1, email=email))
    assert "email" in e.value.fields


@pytest.mark.parametrize("field,value", [("full_name", True), ("father_name", 5), ("email", ["a@b.cc"]), ("student_id", 12345),
                                         ("department", ["x"]), ("accessibility_needs", {"a": 1})])
def test_text_fields_must_be_strings(rd, field, value):
    with pytest.raises(s.ServiceError) as e:
        s.validate_registration(rd(1, **{field: value}))
    assert e.value.fields[field] == "Send this field as text."


@pytest.mark.parametrize("value", ["true", 1, "yes"])
def test_photo_consent_must_be_a_real_boolean(rd, value):
    with pytest.raises(s.ServiceError) as e:
        s.validate_registration(rd(1, photo_consent=value))
    assert "photo_consent" in e.value.fields


def test_photo_consent_booleans_are_kept(rd):
    assert s.validate_registration(rd(1, photo_consent=True))["photo_consent"] is True
    assert s.validate_registration(rd(1))["photo_consent"] is False


def test_one_word_names_are_masked_on_the_public_page():
    assert s.mask_name("李雷") == "李***" and s.mask_name("Madonna") == "M***" and s.mask_name("Ayesha Khan") == "Ayesha K."


def test_unknown_when_filter_is_a_400_not_everything():
    r = Client().get("/api/v1/events/?when=bogus")
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_filter"
    for ok in ("all", "upcoming", "past"):
        assert Client().get(f"/api/v1/events/?when={ok}").status_code == 200


def test_wrong_method_on_a_media_endpoint_is_json_with_allow():
    r = Client().get("/api/v1/media/sign/")
    assert r.status_code == 405 and r["Content-Type"].startswith("application/json")
    assert r.json()["error"]["code"] == "method_not_allowed" and r["Allow"]


def test_duplicate_message_is_the_same_for_any_email(mk_event, register, rd, base):
    ev = mk_event()
    register(ev, 1)
    with pytest.raises(s.ServiceError) as same:
        s.register(ev.pk, rd(1), now=base)
    with pytest.raises(s.ServiceError) as other:
        s.register(ev.pk, rd(1, email="someone.else@x.org"), now=base)
    assert same.value.code == "duplicate_registration" and same.value.message == s.DUPLICATE_MSG
    assert other.value.code == "duplicate_registration" and other.value.message == same.value.message


@pytest.mark.parametrize("raw", ["ß123", "ıCS12"])  # NFKC leaves these non-ASCII; upper() would turn them into SS / I
def test_non_ascii_student_ids_are_refused_not_upper_cased_into_other_letters(raw):
    assert s.normalize_student_id(raw) == ""
    assert not s.SID_RE.match(s.normalize_student_id(raw))


def test_head_on_a_public_json_route_is_answered_like_get():
    r = Client().head("/api/v1/meta/")
    assert r.status_code == 200 and not r.content
