import json, os
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str
    app_env: str = "development"
    # Directory holding the built frontend. Served as static files if it exists.
    client_dist_dir: str = "client/dist"
    # Shared secret Fonio sends as `Authorization: Bearer <secret>` on webhooks.
    # Leave empty to disable verification (local dev only).
    fonio_webhook_secret: str = ""
    # Outbound call credentials / defaults (see bruno/outbound_call.yml).
    fonio_api_key: str = os.environ['FONIO_API_KEY']
    fonio_api_url: str = "https://app.fonio.ai/api/public/v1/outbound_call"
    # Reschedule agent: used for the first / standard recovery call.
    fonio_agent_id: str = os.environ['FONIO_AGENT_ID']
    fonio_from_number: str = os.environ['FROM_NUMBER']
    # When a recovery call ends without a yes (denied / no-answer / voicemail /
    # hung-up) and the slot is still free, automatically call the next-best
    # candidate. Set FONIO_AUTO_RETRY=false to require a manual /recover instead.
    fonio_auto_retry: bool = True
    # Demo roster: people who get called in the live demo, in ranking order
    # (index 0 is called first). Preferred source is a `demo_roster.json` file in
    # the project root (a JSON array of {"name","phone"} objects) so real numbers
    # stay out of git; the DEMO_ROSTER env var is a fallback. When set, seeding
    # creates an isolated demo scenario (its own client) with a pre-cancelled
    # freed slot and these people as the top-ranked candidates. Example file:
    #   [{"name":"Anna","phone":"+43660..."},{"name":"Bert","phone":"+43699..."}]
    demo_roster: str = ""
    demo_roster_file: str = "demo_roster.json"
    # Demo-only convenience: phone numbers of the top 4 waitlist candidates, in
    # ranking order (slot 1 is called first when a slot frees up). Fill in real
    # handsets your team controls (E.164, e.g. +4366012345678). Used as a roster
    # source only when no demo_roster file / DEMO_ROSTER is set.
    demo_candidate_1_phone: str = ""
    demo_candidate_2_phone: str = ""
    demo_candidate_3_phone: str = ""
    demo_candidate_4_phone: str = ""

    def demo_candidate_phones_positional(self) -> list[str]:
        """The 4 demo numbers by slot, blanks KEPT as "" — index = candidate rank.

        Slot 0 (DEMO_CANDIDATE_1_PHONE) is assigned to the best candidate, slot 1
        to the second-best, and so on. A blank slot means that rank is unreachable.
        """
        return [
            self.demo_candidate_1_phone.strip(),
            self.demo_candidate_2_phone.strip(),
            self.demo_candidate_3_phone.strip(),
            self.demo_candidate_4_phone.strip(),
        ]

    def demo_candidate_phones(self) -> list[str]:
        """Configured top-4 demo candidate numbers, in order (blanks dropped)."""
        return [p for p in self.demo_candidate_phones_positional() if p]

    def demo_fallback_number(self) -> str:
        """Number to dial when the chosen candidate has none on file (demo only).

        Lets the demo "just work": click any cancelled slot -> recovery reaches
        this handset. Uses the first configured DEMO_CANDIDATE_n_PHONE.
        """
        phones = self.demo_candidate_phones()
        return phones[0] if phones else ""

    def parsed_demo_roster(self) -> list[dict[str, str]]:
        """Return the demo roster as a list of {name, phone}, in ranking order.

        Reads `demo_roster_file` (project root) first, then the DEMO_ROSTER env
        var, then the DEMO_CANDIDATE_n_PHONE numbers (with placeholder names).
        Tolerant of a missing file or malformed JSON (returns []).
        """
        raw = ""
        path = Path(self.demo_roster_file)
        if path.is_file():
            try:
                raw = path.read_text(encoding="utf-8").strip()
            except OSError:
                raw = ""
        if not raw:
            raw = self.demo_roster.strip()
        if not raw:
            # Fallback: build a roster straight from the candidate phone numbers.
            return [
                {"name": f"Demo Kandidat {i + 1}", "phone": phone}
                for i, phone in enumerate(self.demo_candidate_phones())
            ]
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return []
        roster: list[dict[str, str]] = []
        for entry in data if isinstance(data, list) else []:
            if not isinstance(entry, dict):
                continue
            name = str(entry.get("name", "")).strip()
            phone = str(entry.get("phone", "")).strip()
            if name and phone:
                roster.append({"name": name, "phone": phone})
        return roster


settings = Settings()
