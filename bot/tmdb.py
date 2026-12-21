"""Thin async TMDB client returning compact dicts for the model."""

import httpx

BASE = "https://api.themoviedb.org/3"
LANG = "uk-UA"


class TMDB:
    def __init__(self, key: str, region: str = "UA"):
        # v4 "API Read Access Token" is a JWT (starts with eyJ); v3 key goes as a query param.
        if key.startswith("eyJ"):
            self._auth_params: dict = {}
            headers = {"Authorization": f"Bearer {key}"}
        else:
            self._auth_params = {"api_key": key}
            headers = {}
        self.region = region
        self.http = httpx.AsyncClient(base_url=BASE, headers=headers, timeout=20)
        self._genres: dict[str, dict[str, int]] | None = None

    async def close(self) -> None:
        await self.http.aclose()

    async def _get(self, path: str, **params) -> dict:
        params = {k: v for k, v in params.items() if v is not None}
        r = await self.http.get(path, params={**self._auth_params, "language": LANG, **params})
        r.raise_for_status()
        return r.json()

    # --- helpers -----------------------------------------------------------
    @staticmethod
    def _brief(item: dict, kind: str | None = None) -> dict:
        kind = kind or item.get("media_type")
        date = item.get("release_date") or item.get("first_air_date") or ""
        return {
            "tmdb_id": item["id"],
            "kind": kind,
            "title": item.get("title") or item.get("name"),
            "original_title": item.get("original_title") or item.get("original_name"),
            "year": int(date[:4]) if date[:4].isdigit() else None,
            "rating": round(item.get("vote_average") or 0, 1),
            "votes": item.get("vote_count"),
            "overview": (item.get("overview") or "")[:300],
        }

    async def genre_map(self) -> dict[str, dict[str, int]]:
        """{'movie': {'драма': 18, 'drama': 18, ...}, 'tv': {...}} — Ukrainian and English names."""
        if self._genres is None:
            result: dict[str, dict[str, int]] = {"movie": {}, "tv": {}}
            for kind in ("movie", "tv"):
                for lang in (LANG, "en-US"):
                    data = await self._get(f"/genre/{kind}/list", language=lang)
                    for g in data.get("genres", []):
                        result[kind][g["name"].lower()] = g["id"]
            self._genres = result
        return self._genres

    # --- tools -------------------------------------------------------------
    async def search(self, query: str, kind: str = "any", year: int | None = None) -> list[dict]:
        if kind == "movie":
            data = await self._get("/search/movie", query=query, year=year)
            items = [self._brief(i, "movie") for i in data.get("results", [])]
        elif kind == "tv":
            data = await self._get("/search/tv", query=query, first_air_date_year=year)
            items = [self._brief(i, "tv") for i in data.get("results", [])]
        else:
            data = await self._get("/search/multi", query=query)
            items = [self._brief(i) for i in data.get("results", [])
                     if i.get("media_type") in ("movie", "tv")]
            if year:
                items = [i for i in items if i["year"] in (year - 1, year, year + 1)] or items
        return items[:8]

    async def details(self, tmdb_id: int, kind: str) -> dict:
        d = await self._get(
            f"/{kind}/{tmdb_id}",
            append_to_response="credits,keywords,watch/providers,recommendations",
        )
        out = self._brief(d, kind)
        out["overview"] = d.get("overview") or ""
        out["genres"] = [g["name"] for g in d.get("genres", [])]
        out["countries"] = [c.get("iso_3166_1") for c in d.get("production_countries", [])] \
            or d.get("origin_country", [])
        out["original_language"] = d.get("original_language")
        out["tagline"] = d.get("tagline")
        crew = d.get("credits", {}).get("crew", [])
        if kind == "movie":
            out["runtime_min"] = d.get("runtime")
            out["directors"] = [c["name"] for c in crew if c.get("job") == "Director"]
            out["writers"] = list({c["name"] for c in crew if c.get("department") == "Writing"})[:4]
        else:
            out["creators"] = [c["name"] for c in d.get("created_by", [])]
            out["seasons"] = d.get("number_of_seasons")
            out["episodes"] = d.get("number_of_episodes")
            out["episode_runtime_min"] = (d.get("episode_run_time") or [None])[0]
            out["status"] = d.get("status")  # Ended / Returning Series / Canceled
            out["last_air_date"] = d.get("last_air_date")
            for key in ("last_episode_to_air", "next_episode_to_air"):
                ep = d.get(key)
                if ep:
                    out[key] = {"season": ep.get("season_number"), "episode": ep.get("episode_number"),
                                "name": ep.get("name"), "air_date": ep.get("air_date")}
        out["cast"] = [c["name"] for c in d.get("credits", {}).get("cast", [])[:6]]
        kw = d.get("keywords", {})
        out["keywords"] = [k["name"] for k in (kw.get("keywords") or kw.get("results") or [])][:15]
        out["where_to_watch"] = self._providers(d.get("watch/providers", {}))
        out["tmdb_recommendations"] = [
            self._brief(i, kind) | {"overview": None}
            for i in d.get("recommendations", {}).get("results", [])[:10]
        ]
        return out

    def _providers(self, data: dict) -> dict:
        region = data.get("results", {}).get(self.region)
        if not region:
            return {"region": self.region, "note": "немає даних про легальні сервіси в цьому регіоні"}
        out: dict = {"region": self.region}
        for key, label in (("flatrate", "subscription"), ("free", "free"), ("ads", "with_ads"),
                           ("rent", "rent"), ("buy", "buy")):
            if region.get(key):
                out[label] = [p["provider_name"] for p in region[key]]
        return out

    async def discover(self, kind: str, genres: list[str] | None = None,
                       exclude_genres: list[str] | None = None,
                       year_from: int | None = None, year_to: int | None = None,
                       min_rating: float | None = None, min_votes: int | None = 200,
                       original_language: str | None = None,
                       sort_by: str = "vote_average.desc", page: int = 1) -> dict:
        gmap = (await self.genre_map())[kind]

        def ids(names: list[str] | None) -> tuple[str | None, list[str]]:
            found, unknown = [], []
            for n in names or []:
                gid = gmap.get(n.lower().strip())
                (found if gid else unknown).append(str(gid) if gid else n)
            return (",".join(found) or None), unknown

        with_g, unknown1 = ids(genres)
        without_g, unknown2 = ids(exclude_genres)
        date_key = "primary_release_date" if kind == "movie" else "first_air_date"
        data = await self._get(
            f"/discover/{kind}",
            with_genres=with_g,
            without_genres=without_g,
            **{f"{date_key}.gte": f"{year_from}-01-01" if year_from else None,
               f"{date_key}.lte": f"{year_to}-12-31" if year_to else None},
            **{"vote_average.gte": min_rating, "vote_count.gte": min_votes},
            with_original_language=original_language,
            sort_by=sort_by,
            page=page,
        )
        result = {"results": [self._brief(i, kind) for i in data.get("results", [])[:15]]}
        if unknown1 or unknown2:
            result["unknown_genres"] = unknown1 + unknown2
            result["known_genres"] = sorted({k for k in gmap})
        return result

    async def trending(self, kind: str = "all", window: str = "week") -> list[dict]:
        data = await self._get(f"/trending/{kind}/{window}")
        return [self._brief(i, None if kind == "all" else kind)
                for i in data.get("results", [])
                if kind != "all" or i.get("media_type") in ("movie", "tv")][:15]
