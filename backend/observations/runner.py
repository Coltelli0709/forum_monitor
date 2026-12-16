"""Run the two observation workflows and persist their latest completed runs."""
from dataclasses import asdict
from threading import Lock
from uuid import uuid4

from backend.cleaning.archive import PrunedArchive
from backend.cleaning.pipeline import CleaningPipeline
from backend.core.io_utils import now_iso
from backend.core.jobs import Cancellation
from backend.observations.filings import scan_filings
from backend.observations.official import scan_official, signal_tags
from backend.observations.people import Person, SOURCES, context_reason, official_roster, people_from_news, search_index, unique_people
from backend.observations.web import SourceError, fetch, public_url
from backend.output.observations import latest_observation, persist_observation
from backend.platforms.rendered import is_renderable, render_page


class ObservationBusy(RuntimeError):
    pass


class Observations:
    def __init__(self, settings, catalog, retrieve=fetch):
        self.settings = settings
        self.catalog = catalog
        self.retrieve = retrieve
        self.locks = {mode: Lock() for mode in ("funds", "people")}

    def latest(self, mode: str):
        return latest_observation(self.settings.storage_root_path() / "observations" / mode)

    def run(self, mode: str, query: dict, cancel=None, *, expected_root=None) -> dict:
        token = cancel or Cancellation()
        lock = self.locks[mode]
        if not lock.acquire(blocking=False):
            raise ObservationBusy("这个模式正在采集，请等当前任务完成")
        try:
            settings = self.settings.load()
            root = self.settings.storage_root_path(settings)
            if expected_root is not None and expected_root != root:
                raise ValueError("采集目录已变更")
            token.check()
            run_id = uuid4().hex[:12]
            archive = PrunedArchive(root, settings)
            pipeline = CleaningPipeline(settings)
            source_list, rows, persons = self._funds(query, token) if mode == "funds" else self._people(query, token)
            token.check()
            pruned = 0
            kept = []
            for article, attributes, rule in rows:
                token.check()
                data = {**asdict(article), **attributes}
                decision = pipeline.check_text(f"{article.title}\n{article.content}", "关键词")
                reason, stage = rule if rule else (decision.reason, decision.stage)
                if reason:
                    archive.save(mode, attributes["source"], article.title, article.url, reason=reason,
                                 stage=stage, captured=data)
                    pruned += 1
                else:
                    kept.append(data)
            kept.sort(key=lambda row: row["published"], reverse=True)
            folder = root / "observations" / mode
            result = {
                "id": run_id, "completed_at": now_iso(), "query": query, "items": kept,
                "pruned_count": pruned, "people": [asdict(person) for person in persons],
                "sources": source_list,
            }
            token.check()
            return persist_observation(folder, mode, result)
        finally:
            lock.release()

    def _pdf(self, token):
        return token.wrap((lambda url: fetch(url, pdf=True)) if self.retrieve is fetch else self.retrieve)

    def _scan(self, url, query, token):
        render = None
        if self.retrieve is fetch and is_renderable(url):
            selector = '.news-list-layout .news-item, a[href*="/news/"]:not([href$="/news/"])' if "byd" in url else 'main article, a[href$=".pdf"], time'
            render = lambda target: render_page(target, selector, token, news_dates=(query["start"], query["end"]))
        return scan_official(token.wrap(self.retrieve), url, query["start"], query["end"],
                             cancel=token, render=render, retrieve_pdf=self._pdf(token))

    def _funds(self, query, token):
        organizations = {row.id: row for row in self.catalog.entries()}
        selected = [organizations.get(identifier) for identifier in dict.fromkeys(query["organizations"])]
        if (not selected and not query.get("filings")) or any(row is None for row in selected):
            raise ValueError("请从目录勾选需要采集的单位")

        def scan(org):
            symbol = org if isinstance(org, str) else ""
            label = "上市公告 · " + symbol if symbol else org.name
            try:
                partial = False
                if symbol:
                    articles, note, partial = scan_filings(symbol, query, self.retrieve, self._pdf(token), token)
                else:
                    articles, note = self._scan(org.news_url, query, token)
                state = "partial" if partial else ("ok" if articles else "empty")
                status = {"name": label, "count": len(articles), "status": state, "message": note}
            except SourceError as exc:
                return {"name": label, "status": "error", "message": str(exc)}, []
            found = []
            seen = set()
            for article in articles:
                if article.url in seen:
                    continue
                seen.add(article.url)
                tags = signal_tags(article)
                rule = ("未命中投资、采购、合作等意向关键词", "资金意向") if query["signals_only"] and not tags else None
                attributes = {"source": label, "tags": tags}
                if symbol:
                    attributes["symbol"] = symbol
                found.append((article, attributes, rule))
            return status, found

        scans = list(token.map(scan, selected, 3))
        for symbol in query.get("filings", []):
            token.check()
            scans.append(scan(symbol))
        return [status for status, _ in scans], [row for _, rows in scans for row in rows], []

    def _people(self, query, token):
        retrieve = token.wrap(self.retrieve)
        industry, company, name = (query[key].strip() for key in ("industry", "company", "name"))
        if not any((industry, company, name)):
            raise ValueError("请选行业或填写公司名、姓名关键词")
        leader_url = query["leader_url"].strip()
        if leader_url:
            try:
                leader_url = public_url(leader_url)
            except SourceError as exc:
                raise ValueError(str(exc)) from exc
        organizations = self.catalog.find(industry, company) if (industry or company) else []
        roster_sources = [(row.name, row.leaders_url or row.news_url) for row in organizations[:4]]
        if leader_url:
            roster_sources.insert(0, (company or "", leader_url))
        source_list = []
        if len(organizations) > 4:
            source_list.append({"name": "单位目录", "status": "empty", "message": "本次查前 4 家；可填公司名缩小范围"})
        people = []

        def roster(source):
            label, url = source
            display = label or "指定管理层页面"
            try:
                found = official_roster(retrieve, url, label, retrieve_pdf=self._pdf(token))
                return {"name": display, "count": len(found), "status": "ok" if found else "empty",
                        "message": "官网管理资料" if found else "未提取到职级和姓名配对"}, found
            except SourceError as exc:
                return {"name": display, "status": "error", "message": str(exc)}, []

        for status, found in token.map(roster, roster_sources, 4):
            source_list.append(status)
            people.extend(found)
        if company and not any(not name or name.casefold() in person.name.casefold() for person in people):
            try:
                articles, _ = search_index(retrieve, company + " 高管", "news", query["start"], query["end"])
                people.extend(people_from_news(articles, company))
                source_list.append({"name": "公开报道 · 职级线索", "status": "ok" if people else "empty",
                                    "message": "报道提到的职级需核验" if people else "未提取到职级线索"})
            except SourceError as exc:
                source_list.append({"name": "公开报道 · 职级线索", "status": "error", "message": str(exc)})
        if name:
            people = [person for person in people if name.casefold() in person.name.casefold()]
            if not people:
                inferred_company = organizations[0].name if len(organizations) == 1 else company
                people = [Person(name, company=inferred_company)]
        people = unique_people(people)
        if len(people) > 6:
            source_list.append({"name": "候选人员", "status": "empty", "message": "本次查前 6 位；可填姓名关键词缩小范围"})
        if not people:
            source_list.append({"name": "候选人员", "status": "empty", "message": "未找到候选，可补充管理层页面或姓名关键词"})
        people = people[:6]
        sources = list(dict.fromkeys(query["platforms"]))
        tasks = [(person, platform) for person in people for platform in sources if platform != "official"]
        distinct = {}
        if "official" in sources:
            targets = [organization for organization in organizations if any(
                person.company == organization.name for person in people
            )]
            if not targets:
                source_list.append({"name": "公司官网", "status": "empty", "message": "未匹配可读取的官网栏目"})

            def official(organization):
                try:
                    articles, note = self._scan(organization.news_url, query, token)
                    matches = [(article, person) for article in articles for person in people
                               if person.company == organization.name and person.name.casefold() in (article.title + article.content).casefold()]
                    status = {"name": f"公司官网 · {organization.name}", "count": len(matches),
                              "status": "ok" if matches else "empty", "message": note}
                    return status, matches
                except SourceError as exc:
                    return {"name": f"公司官网 · {organization.name}", "status": "error", "message": str(exc)}, []

            for status, matches in token.map(official, targets, 3):
                source_list.append(status)
                for article, person in matches:
                    details = {"source": "公司官网", "person": person.name, "company": person.company}
                    distinct[("公司官网", article.url, person.name, person.company)] = (article, details, None)

        def search(task):
            person, platform = task
            label = SOURCES[platform][0]
            display = f"{person.name} · {label}"
            try:
                found, undated = search_index(retrieve, person.name, platform, query["start"], query["end"])
                status = {"name": display, "count": len(found), "status": "ok" if found else "empty",
                          "message": f"公开索引 · {undated} 条无发布日期" if undated else "公开索引"}
                rows = []
                for article, _ in found[:20]:
                    reason = context_reason(article, person) if query["prune_namesakes"] else ""
                    rows.append((article, {"source": label, "person": person.name, "company": person.company},
                                 (reason, "同名语境") if reason else None))
                return status, rows
            except SourceError as exc:
                return {"name": display, "status": "error", "message": str(exc)}, []

        for status, rows in token.map(search, tasks, 8):
            source_list.append(status)
            for article, attributes, rule in rows:
                key = (attributes["source"], article.url, attributes["person"], attributes["company"])
                distinct.setdefault(key, (article, attributes, rule))
        return source_list, list(distinct.values()), people
