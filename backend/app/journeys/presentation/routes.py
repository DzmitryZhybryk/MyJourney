from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status

from app.journeys.application.ports.journey_repository import JourneyFilters
from app.journeys.application.schemas.commands import (
    CreateJourneyCommand,
    EstimateJourneyDistanceCommand,
    GetJourneysCommand,
    GetMovementsMapCommand,
    MoveJourneyCommand,
    UpdateJourneyCommand,
)
from app.journeys.application.services.journey import JourneyService
from app.journeys.presentation.dependencies import journey_service_dependency
from app.journeys.presentation.responses import (
    CREATE_JOURNEY_RESPONSES,
    DELETE_JOURNEY_RESPONSES,
    ESTIMATE_JOURNEY_DISTANCE_RESPONSES,
    GET_JOURNEY_YEARS_RESPONSES,
    GET_JOURNEYS_GLOBE_RESPONSES,
    GET_JOURNEYS_MAP_RESPONSES,
    GET_JOURNEYS_RESPONSES,
    GET_MOVEMENTS_MAP_RESPONSES,
    MOVE_JOURNEY_RESPONSES,
    UPDATE_JOURNEY_RESPONSES,
)
from app.journeys.presentation.schemas import (
    CreateJourneyRequest,
    EstimateJourneyDistanceRequest,
    EstimateJourneyDistanceResponse,
    GetJourneysGlobeResponse,
    GetJourneysMapResponse,
    GetJourneysRequest,
    GetJourneysResponse,
    GetJourneyYearsResponse,
    GetMovementsMapRequest,
    GetMovementsMapResponse,
    MoveJourneyRequest,
    MoveJourneyResponse,
    UpdateJourneyRequest,
)
from app.shared.infra.jwt.dependency import current_user_id_dependency
from app.shared.pagination.cursor import CursorPageQuery

journey_router = APIRouter()


@journey_router.post(
    "/",
    status_code=status.HTTP_201_CREATED,
    responses=CREATE_JOURNEY_RESPONSES,
)
async def create_journey(
    *,
    body: CreateJourneyRequest,
    user_id: Annotated[UUID, Depends(current_user_id_dependency)],
    journey_service: Annotated[JourneyService, Depends(journey_service_dependency)],
) -> Response:
    command = CreateJourneyCommand(
        origin_city_id=body.origin_city_id,
        destination_city_id=body.destination_city_id,
        transport_type=body.transport_type,
        traveled_year=body.traveled_year,
    )
    await journey_service.create_journey(user_id=user_id, command=command)
    return Response(status_code=status.HTTP_201_CREATED)


@journey_router.put(
    "/{journey_id}/",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=UPDATE_JOURNEY_RESPONSES,
)
async def update_journey(
    *,
    journey_id: UUID,
    body: UpdateJourneyRequest,
    user_id: Annotated[UUID, Depends(current_user_id_dependency)],
    journey_service: Annotated[JourneyService, Depends(journey_service_dependency)],
) -> Response:
    command = UpdateJourneyCommand(
        origin_city_id=body.origin_city_id,
        destination_city_id=body.destination_city_id,
        transport_type=body.transport_type,
        traveled_year=body.traveled_year,
    )
    await journey_service.update_journey(user_id=user_id, journey_id=journey_id, command=command)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@journey_router.delete(
    "/{journey_id}/",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=DELETE_JOURNEY_RESPONSES,
)
async def delete_journey(
    *,
    journey_id: UUID,
    user_id: Annotated[UUID, Depends(current_user_id_dependency)],
    journey_service: Annotated[JourneyService, Depends(journey_service_dependency)],
) -> Response:
    await journey_service.delete_journey(user_id=user_id, journey_id=journey_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@journey_router.post(
    "/{journey_id}/move/",
    response_model=MoveJourneyResponse,
    responses=MOVE_JOURNEY_RESPONSES,
)
async def move_journey(
    *,
    journey_id: UUID,
    body: MoveJourneyRequest,
    user_id: Annotated[UUID, Depends(current_user_id_dependency)],
    journey_service: Annotated[JourneyService, Depends(journey_service_dependency)],
) -> MoveJourneyResponse:
    command = MoveJourneyCommand(neighbor_journey_id=body.neighbor_journey_id, placement=body.placement)
    result = await journey_service.move_journey(user_id=user_id, journey_id=journey_id, command=command)
    return MoveJourneyResponse.model_validate(result, from_attributes=True)


@journey_router.get(
    "/distance/",
    response_model=EstimateJourneyDistanceResponse,
    responses=ESTIMATE_JOURNEY_DISTANCE_RESPONSES,
    dependencies=[Depends(current_user_id_dependency)],
)
async def estimate_journey_distance(
    *,
    query: Annotated[EstimateJourneyDistanceRequest, Query()],
    journey_service: Annotated[JourneyService, Depends(journey_service_dependency)],
) -> EstimateJourneyDistanceResponse:
    command = EstimateJourneyDistanceCommand(
        origin_city_id=query.origin_city_id,
        destination_city_id=query.destination_city_id,
    )
    result = await journey_service.estimate_journey_distance(command)
    return EstimateJourneyDistanceResponse.model_validate(result, from_attributes=True)


@journey_router.get(
    "/",
    response_model=GetJourneysResponse,
    responses=GET_JOURNEYS_RESPONSES,
)
async def get_journeys(
    *,
    query: Annotated[GetJourneysRequest, Query()],
    user_id: Annotated[UUID, Depends(current_user_id_dependency)],
    journey_service: Annotated[JourneyService, Depends(journey_service_dependency)],
) -> GetJourneysResponse:
    command = GetJourneysCommand(
        page=CursorPageQuery(cursor=query.cursor, limit=query.limit),
        filters=JourneyFilters(
            year_from=query.year_from,
            year_to=query.year_to,
            transport_types=query.transport_type,
        ),
    )
    result = await journey_service.get_journeys(user_id=user_id, command=command)
    return GetJourneysResponse.model_validate(result, from_attributes=True)


@journey_router.get(
    "/years/",
    response_model=GetJourneyYearsResponse,
    responses=GET_JOURNEY_YEARS_RESPONSES,
)
async def get_journey_years(
    *,
    user_id: Annotated[UUID, Depends(current_user_id_dependency)],
    journey_service: Annotated[JourneyService, Depends(journey_service_dependency)],
) -> GetJourneyYearsResponse:
    result = await journey_service.get_journey_years(user_id)
    return GetJourneyYearsResponse.model_validate(result, from_attributes=True)


@journey_router.get(
    "/map/",
    response_model=GetJourneysMapResponse,
    responses=GET_JOURNEYS_MAP_RESPONSES,
)
async def get_journeys_map(
    *,
    user_id: Annotated[UUID, Depends(current_user_id_dependency)],
    journey_service: Annotated[JourneyService, Depends(journey_service_dependency)],
) -> GetJourneysMapResponse:
    result = await journey_service.get_journeys_map(user_id)
    return GetJourneysMapResponse.model_validate(result, from_attributes=True)


@journey_router.get(
    "/globe/",
    response_model=GetJourneysGlobeResponse,
    responses=GET_JOURNEYS_GLOBE_RESPONSES,
)
async def get_journeys_globe(
    *,
    user_id: Annotated[UUID, Depends(current_user_id_dependency)],
    journey_service: Annotated[JourneyService, Depends(journey_service_dependency)],
) -> GetJourneysGlobeResponse:
    result = await journey_service.get_journeys_globe(user_id)
    return GetJourneysGlobeResponse.model_validate(result, from_attributes=True)


@journey_router.get(
    "/movements/",
    response_model=GetMovementsMapResponse,
    responses=GET_MOVEMENTS_MAP_RESPONSES,
)
async def get_movements_map(
    *,
    filters: Annotated[GetMovementsMapRequest, Query()],
    user_id: Annotated[UUID, Depends(current_user_id_dependency)],
    journey_service: Annotated[JourneyService, Depends(journey_service_dependency)],
) -> GetMovementsMapResponse:
    command = GetMovementsMapCommand(filters.transport_type)
    result = await journey_service.get_movements_map(user_id=user_id, command=command)
    return GetMovementsMapResponse.model_validate(result, from_attributes=True)
