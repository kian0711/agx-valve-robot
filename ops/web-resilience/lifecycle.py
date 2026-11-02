#!/usr/bin/env python3
"""Log only allowlisted unit lifecycle fields, never credentials or environment."""
import datetime,json,os,sys
print(json.dumps({'event':'agx-web-'+sys.argv[1],'time':datetime.datetime.now(datetime.timezone.utc).isoformat(),'pid':os.getpid(),'release':'web-resilience-v1','service_result':os.environ.get('SERVICE_RESULT'),'exit_code':os.environ.get('EXIT_CODE'),'exit_status':os.environ.get('EXIT_STATUS')},ensure_ascii=False),flush=True)
