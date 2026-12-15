#!/usr/bin/env python3

from typing import Annotated

from chatkit.server import StreamingResult
from chatkit.store import NotFoundError
from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

from chatkit_app.context import CkRequestContext, ck_services
from chatkit_app.server import ShopChatKitServer
from chatkit_app.store import SqliteStore
from deps import ActorDep, CurrentUser, SvcDep, get_confuzilla, get_reviewer


def get_chatkit_server(
    svc: SvcDep, reviewer=Depends(get_reviewer), confuzilla=Depends(get_confuzilla),
) -> ShopChatKitServer:
    """Provider serwera ChatKit (testy podmieniają go przez app.dependency_overrides)."""
    return _cached_server(svc, reviewer, confuzilla)


_SERVERS: dict[int, ShopChatKitServer] = {}


def _cached_server(svc, reviewer, confuzilla=None) -> ShopChatKitServer:
    server = _SERVERS.get(id(svc))
    if server is None:
        server = _SERVERS[id(svc)] = ShopChatKitServer(SqliteStore(svc.db), reviewer, confuzilla=confuzilla)
    return server


ServerDep = Annotated[ShopChatKitServer, Depends(get_chatkit_server)]


def build_router() -> APIRouter:
    router = APIRouter(prefix="/ck", tags=["chatkit"])

    @router.post("/chatkit")
    async def chatkit_endpoint(
        request: Request, user: CurrentUser, actor: ActorDep, svc: SvcDep, server: ServerDep
    ) -> Response:
        """Jedyny endpoint protokołu ChatKit (wątki, elementy, akcje, strumień SSE).

        Użytkownik pochodzi z ciasteczka sesji (jak w /api/*); trafia do magazynu i narzędzi jako CkRequestContext.
        """
        context = CkRequestContext(user=user, actor=actor, svc=ck_services(svc, server.store))
        try:
            result = await server.process(await request.body(), context)
        except NotFoundError:
            return JSONResponse(status_code=404, content={"detail": "Nie znaleziono."})
        if isinstance(result, StreamingResult):
            return StreamingResponse(result, media_type="text/event-stream")
        return Response(content=result.json, media_type="application/json")

    return router
