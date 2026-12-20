import cv2
import asyncio
import uuid
import time
import math
from datetime import datetime, timezone
from typing import Dict, Any, List

from app.config import settings
from app.core.event_bus import event_bus
from app.ml.calibration import Calibration, LineCounter, Point

class VideoProcessor:
    def __init__(
        self,
        ml_pipeline,
        process_fps: int = None,
        process_every_frame: bool = None,
        max_frames: int = None,
        source: str = "real",
    ):
        self.pipeline = ml_pipeline
        self.source = source
        # `is not None` rather than `or`: 0 is a meaningful value for these and
        # would otherwise silently fall back to the setting.
        self.process_fps = (
            process_fps if process_fps is not None else settings.VIDEO_PROCESS_FPS
        )
        self.process_every_frame = (
            process_every_frame if process_every_frame is not None else settings.PROCESS_EVERY_FRAME
        )
        self.max_frames = max_frames if max_frames is not None else settings.MAX_FRAMES

        self.plate_detection_attempts = 0
        self.plate_observations = 0
        self.ocr_attempts = 0
        self.ocr_successes = 0

        # Timing Accumulators
        self.time_video_open = 0.0
        self.time_frame_read = 0.0
        self.time_vehicle_detect = 0.0
        self.time_plate_detect = 0.0
        self.time_ocr = 0.0
        self.time_db_event = 0.0

        # TrackProcessingState
        self.track_states: Dict[str, Dict[str, Any]] = {}
        self.counter = LineCounter(Calibration.model_validate(getattr(ml_pipeline, 'camera_calibration', {}) or {}))
        self.crossing_totals = {}

    def _get_track_state(self, track_id: str) -> Dict[str, Any]:
        if track_id not in self.track_states:
            self.track_states[track_id] = {
                'last_plate_check': -100.0,
                'highest_emitted_confidence': 0.0,
                'last_emitted_time': -100.0,
            }
        return self.track_states[track_id]

    async def process_video(self, video_path: str, camera_id: str, job_id: str = None) -> Dict[str, Any]:
        self.job_id = job_id
        self.processing_id = job_id or uuid.uuid4().hex
        t0 = time.time()
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            cap.release()
            raise ValueError('Could not decode uploaded video. Check the file format and codec.')
        self.time_video_open += time.time() - t0

        source_fps = cap.get(cv2.CAP_PROP_FPS)
        if not math.isfinite(source_fps) or source_fps <= 0:
            source_fps = 30.0

        reported_frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        frames_total = int(reported_frames) if math.isfinite(reported_frames) and reported_frames > 0 else 0
        if self.process_every_frame:
            frame_skip = 1
        else:
            if self.process_fps <= 0:
                cap.release()
                raise ValueError('Sampling FPS must be positive')
            frame_skip = max(1, int(source_fps / self.process_fps))
        required_frames = frames_total if self.max_frames == 0 else min(frames_total, self.max_frames * frame_skip)
        if required_frames > settings.MAX_DECODED_FRAMES or required_frames / source_fps > settings.MAX_VIDEO_SECONDS:
            cap.release()
            raise ValueError('Requested video analysis exceeds configured duration/frame limits. Trim the clip or request a smaller sample.')

        # Phase 2: Decoupled Ingestion Queue
        frame_queue = asyncio.Queue(maxsize=2) # Bounded queue for backpressure
        self.early_terminate_flag = False
        read_task = None

        async def frame_producer():
            nonlocal read_task
            try:
                f_idx = 0
                while not self.early_terminate_flag:
                    t_start_read = time.time()

                    # Use executor to avoid blocking the event loop with OpenCV
                    from app.core.job_manager import job_manager
                    read_task = asyncio.create_task(job_manager.run_in_executor(cap.read))
                    ret, frame = await asyncio.shield(read_task)
                    self.time_frame_read += time.time() - t_start_read

                    if not ret:
                        break

                    f_idx += 1
                    if f_idx > settings.MAX_DECODED_FRAMES or f_idx / source_fps > settings.MAX_VIDEO_SECONDS:
                        raise ValueError('Video exceeds configured duration/frame limits. Trim the clip or request a smaller sample.')

                    if f_idx % frame_skip != 0:
                        continue

                    # Put to queue, applies backpressure if consumer is slow
                    await frame_queue.put({
                        'frame': frame,
                        'frame_idx': f_idx,
                        'current_video_time': f_idx / source_fps
                    })
                    if self.max_frames > 0 and f_idx >= self.max_frames * frame_skip:
                        break

            except Exception as exc:
                # Surface reader failures to the consumer instead of waiting forever.
                await frame_queue.put({'error': exc})

            # EOF marker
            await frame_queue.put(None)

        producer_task = asyncio.create_task(frame_producer())

        try:
            frames_processed = 0
            finalized_events = []

            start_time = time.time()

            while True:
                from app.core.job_manager import job_manager
                job_manager.check_cancelled(job_id)
                if self.early_terminate_flag:
                    break

                queue_item = await frame_queue.get()
                if queue_item is None:
                    frame_queue.task_done()
                    break

                if 'error' in queue_item:
                    raise queue_item['error']
                frame = queue_item['frame']
                frame_idx = queue_item['frame_idx']
                current_video_time = queue_item['current_video_time']

                if self.max_frames > 0 and frames_processed >= self.max_frames:
                    self.early_terminate_flag = True
                    break

                frames_processed += 1
                job_manager.update_progress(job_id, frames_processed / max(frames_total / frame_skip, 1) * 0.8, 'detecting')

                # Phase 1: Detect and Track
                # Run in executor to prevent blocking the asyncio event loop
                t_start_detect = time.time()
                from app.core.job_manager import job_manager
                tracked_vehicles, lost_tracks = await job_manager.run_in_executor(
                    self.pipeline.detect_and_track_with_lost, camera_id, frame
                )
                self.time_vehicle_detect += time.time() - t_start_detect

                for tv in tracked_vehicles:
                    if not tv.get('observed', True):
                        continue
                    height, width = frame.shape[:2]
                    box = tv['box']
                    track_id = f"{camera_id}_track_{tv['track_id']}"
                    point = Point(x=max(0, min(1, (box[0] + box[2]) / (2 * width))),
                                  y=max(0, min(1, (box[1] + box[3]) / (2 * height))))
                    for crossing in self.counter.observe(track_id, point):
                        key = (crossing['line_id'], crossing['direction'])
                        self.crossing_totals.setdefault(key, {**crossing, 'count': 0})['count'] += 1
                        crossing_id = uuid.uuid5(uuid.NAMESPACE_URL,
                            f"{self.processing_id}:{camera_id}:{track_id}:{crossing['line_id']}:{crossing['direction']}").hex
                        await event_bus.publish('traffic.crossing', {
                            'id': crossing_id, 'job_id': job_id, 'camera_id': camera_id, 'track_id': track_id,
                            **crossing, 'vehicle_type': tv.get('class_name'), 'video_time': current_video_time,
                            'calibration_version': getattr(self.pipeline, 'calibration_version', 0), 'source': self.source})

                for tv in tracked_vehicles:
                    if not tv.get('observed', True):
                        continue
                    vx1, vy1, vx2, vy2 = tv['box']
                    h, w = frame.shape[:2]
                    vx1, vy1 = max(0, vx1), max(0, vy1)
                    vx2, vy2 = min(w, vx2), min(h, vy2)

                    # Skip tiny far-away background cars where plate is impossible to read
                    if (vx2 - vx1) < 60 or (vy2 - vy1) < 60:
                        continue

                    vehicle_crop = frame[vy1:vy2, vx1:vx2]
                    track_id = f"{camera_id}_track_{tv['track_id']}" # Camera isolation

                    # Update best vehicle crop for Re-ID
                    self.pipeline.track_observation_buffer.update_vehicle_frame(
                        track_id=track_id,
                        candidate_frame=vehicle_crop,
                        detection=tv
                    )

                    state = self._get_track_state(track_id)

                    # Sample plate detections throughout the clip, retaining only the
                    # clearest bounded set. OCR happens when the track is finalized so
                    # an early confident mistake cannot hide a later readable plate.
                    if current_video_time - state['last_plate_check'] >= settings.PLATE_CHECK_INTERVAL_SECONDS:
                        self.plate_detection_attempts += 1
                        state['last_plate_check'] = current_video_time
                        started = time.perf_counter()
                        candidates = await job_manager.run_in_executor(
                            self.pipeline.extract_plate_candidates, vehicle_crop, vx1, vy1
                        )
                        self.time_plate_detect += time.perf_counter() - started
                        for candidate in candidates:
                            candidate.update(track_id=track_id, frame_number=frame_idx,
                                             video_time=current_video_time,
                                             timestamp=datetime.now(timezone.utc).isoformat())
                            self.pipeline.track_observation_buffer.add_plate_candidate(
                                track_id, candidate, settings.MAX_OCR_ATTEMPTS_PER_TRACK
                            )

                # Handle lost tracks
                t_start_db = time.time()
                tasks = []
                for lt in lost_tracks:
                    track_id = f"{camera_id}_track_{lt['track_id']}"
                    self.counter.forget(track_id)
                    tasks.append(self._finalize_track(camera_id, track_id))
                if tasks:
                    events = await asyncio.gather(*tasks)
                    finalized_events.extend([e for e in events if e])
                self.time_db_event += time.time() - t_start_db

                # Publish video progress
                if job_id and frames_processed % 10 == 0:
                    await event_bus.publish("video.progress", {
                        "job_id": job_id,
                        "status": "processing",
                        "frames_total": frames_total,
                        "frames_sampled": frames_processed,
                        "plates_recognized": self.ocr_successes,
                        "progress": frames_processed / (frames_total / frame_skip) if frames_total > 0 and frame_skip > 0 else 0
                    })

                frame_queue.task_done()

            # Wait for producer to finish (it should be done if we received None or early termination)
            if self.early_terminate_flag:
                producer_task.cancel()
                try:
                    await producer_task
                except asyncio.CancelledError:
                    pass
            else:
                await producer_task

            # Finalize any remaining tracks when video ends
            job_manager.check_cancelled(job_id)
            job_manager.update_progress(job_id, 0.8, 'recognizing')
            t_start_db = time.time()
            remaining_tracks = list(self.pipeline.track_observation_buffer.tracks.keys())
            tasks = []
            for track_id in remaining_tracks:
                if track_id.startswith(f"{camera_id}_"):
                    tasks.append(self._finalize_track(camera_id, track_id))
            if tasks:
                events = await asyncio.gather(*tasks)
                finalized_events.extend([e for e in events if e])
            self.time_db_event += time.time() - t_start_db


            # Sort tracks so that vehicles with detected plates appear at the TOP
            finalized_events.sort(
                key=lambda e: (
                    1 if e.get("plate", {}).get("text") else 0,
                    e.get("plate", {}).get("confidence") or 0.0
                ),
                reverse=True
            )

            detected_plates = [
                e.get("plate", {}).get("text")
                for e in finalized_events
                if e.get("plate", {}).get("text")
            ]

            return {
                "status": "success",
                "camera_id": camera_id,
                "job_id": job_id,
                "detected_plates": detected_plates,
                "best_plate": detected_plates[0] if detected_plates else None,
                "frames_total": frames_total,
                "frames_processed": frames_processed,
                "plate_detection_attempts": self.plate_detection_attempts,
                "plate_observations": self.plate_observations,
                "ocr_attempts": self.ocr_attempts,
                "ocr_successes": self.ocr_successes,
                "tracks_processed": len(finalized_events),
                "tracks": finalized_events,
                "line_crossings": list(self.crossing_totals.values()),
                "total_processing_ms": (time.time() - start_time) * 1000,
                "timings": {
                    "T1_video_open": self.time_video_open,
                    "T2_frame_read": self.time_frame_read,
                    "T3_vehicle_detect": self.time_vehicle_detect,
                    "T4_plate_detect": self.time_plate_detect,
                    "T5_ocr": self.time_ocr,
                    "T6_db_event": self.time_db_event,
                    "total_wall_clock": time.time() - start_time
                }
            }


        finally:
            if not producer_task.done():
                producer_task.cancel()
            try:
                await producer_task
            except asyncio.CancelledError:
                pass
            if read_task is not None:
                try:
                    await read_task
                except Exception:
                    pass  # Reader errors were already passed through the queue.
            cap.release()

    async def _evaluate_active_search(self, camera_id: str, track_id: str, plate_info: Dict[str, Any], current_video_time: float, vehicle_crop: Any, timings: Dict[str, float] = {}):
        from app.services.search import search_manager
        from app.services.camera_metadata import get_camera_coordinates
        import base64

        plate_text = plate_info.get('text')
        confidence = plate_info.get('confidence') or 0.0

        if not plate_text or confidence < 0.6:  # Minimum threshold for provisional check
            return

        if not search_manager.is_target(plate_text):
            return

        state = self._get_track_state(track_id)

        # Determine if we should emit provisional or update
        event_type = None

        if state['highest_emitted_confidence'] == 0.0:
            # First time matching this track
            event_type = "vehicle.search_match"
        else:
            # Check cooldown and confidence improvement
            time_since_emit = current_video_time - state['last_emitted_time']
            if time_since_emit >= settings.SEARCH_MATCH_COOLDOWN_SECONDS and confidence > state['highest_emitted_confidence'] + 0.02:
                event_type = "vehicle.search_match_update"

        if event_type:
            state['highest_emitted_confidence'] = confidence
            state['last_emitted_time'] = current_video_time

            # Encode image
            b64_img = None
            if vehicle_crop is not None:
                success, buffer = cv2.imencode('.jpg', vehicle_crop)
                if success:
                    b64_img = base64.b64encode(buffer).decode('utf-8')

            camera_coords = get_camera_coordinates(camera_id)

            payload = {
                "type": event_type,
                "plate": plate_text,
                "camera_id": camera_id,
                "camera_coords": camera_coords,
                "track_id": track_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "ocr_confidence": confidence,
                "image_data": f"data:image/jpeg;base64,{b64_img}" if b64_img else None,
                "timings": timings
            }

            await event_bus.publish(event_type, payload)

            if event_type == "vehicle.search_match":
                return True

        return False

    async def _finalize_track(self, camera_id: str, track_id: str) -> Dict[str, Any]:
        """Runs the ReID on the best frame, aggregates temporal plates, and emits vehicle.finalized event."""

        from app.core.job_manager import job_manager
        buffer = self.pipeline.track_observation_buffer
        best_data = buffer.get_best(track_id)
        if not best_data or best_data['best_frame'] is None:
            buffer.finalize(track_id)
            self.track_states.pop(track_id, None)
            return None

        for candidate in best_data.get('plate_candidates', []):
            job_manager.check_cancelled(getattr(self, 'job_id', None))
            obs = await job_manager.run_in_executor(self.pipeline.recognize_plate_candidate, candidate)
            self.ocr_attempts += obs.get('ocr_attempts', 1)
            self.plate_observations += 1
            self.ocr_successes += int(bool(obs.get('ocr_text')))
            self.time_ocr += obs.get('timing', {}).get('ocr_duration', 0.0)
            buffer.add_plate_observation(track_id, obs)
        plate_info = buffer.aggregate_plate_observations(track_id)
        job_manager.check_cancelled(getattr(self, 'job_id', None))
        candidates = best_data.get('plate_candidates', [])
        if candidates:
            import base64
            # A small source-crop preview makes disagreements reviewable. It is
            # evidence only; never render or invent characters from a prediction.
            encoded, image = cv2.imencode('.jpg', candidates[0]['_crop'], [cv2.IMWRITE_JPEG_QUALITY, 90])
            if encoded:
                plate_info['crop_image'] = 'data:image/jpeg;base64,' + base64.b64encode(image).decode('ascii')
        crop = best_data['best_frame']
        tv = best_data['best_detection']
        extracted_id = await job_manager.run_in_executor(
            self.pipeline.extract_identity, crop,
            tv.get('class_name', 'car'), tv.get('confidence', 0.9)
        )
        job_manager.check_cancelled(getattr(self, 'job_id', None))
        await self._evaluate_active_search(camera_id, track_id, plate_info,
                                          self._get_track_state(track_id)['last_plate_check'], crop)
        buffer.finalize(track_id)
        self.track_states.pop(track_id, None)

        vx1, vy1, vx2, vy2 = tv['box']

        job_id = getattr(self, 'job_id', None)
        event_id = (f"evt_{uuid.uuid5(uuid.NAMESPACE_URL, f'{job_id}:{camera_id}:{track_id}').hex}"
                    if job_id else f"evt_{uuid.uuid4().hex}")
        timestamp = datetime.now(timezone.utc).isoformat()

        payload = {
            "event_id": event_id,
            "schema_version": "1.0",
            "type": "vehicle.finalized", # strict event schema
            "track_id": track_id,
            "camera_id": camera_id,
            "timestamp": timestamp,
            "vehicle": {**extracted_id['vehicle'], "bbox": [vx1, vy1, vx2, vy2], "color": None, "make": None, "model": None},
            "plate": plate_info,
            "reid": extracted_id['reid'],
            "source": self.source
        }

        # Publish to the unified backend systems
        await event_bus.publish("vehicle.observation", payload)

        return payload
