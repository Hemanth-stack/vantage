"""
GitHub Ingest Adapter

Receives webhook events for deploy/change tracking.
Maps to ChangeEvent entities.
"""

import hashlib
import hmac
from datetime import datetime
from typing import Optional
from uuid import UUID

from app.core.config import get_settings
from app.core.constants import VendorSource
from app.core.schemas import ChangeEvent

settings = get_settings()


# =============================================================================
# GITHUB WEBHOOK HANDLER
# =============================================================================

class GitHubWebhookHandler:
    """
    Handles GitHub webhook events.
    
    Converts push/deployment events to ChangeEvent.
    """
    
    def __init__(self, tenant_id: UUID):
        self.tenant_id = tenant_id
    
    def verify_signature(
        self,
        payload: bytes,
        signature: str,
        secret: str,
    ) -> bool:
        """Verify GitHub webhook signature."""
        if not signature.startswith("sha256="):
            return False
        
        expected = hmac.new(
            secret.encode(),
            payload,
            hashlib.sha256,
        ).hexdigest()
        
        return hmac.compare_digest(
            signature.split("=")[1],
            expected,
        )
    
    def handle_push(self, payload: dict) -> Optional[ChangeEvent]:
        """
        Handle push event.
        
        Maps to ChangeEvent with commit details.
        """
        try:
            # Extract repository info
            repo = payload.get("repository", {})
            repo_name = repo.get("full_name", "")
            
            # Get head commit
            head_commit = payload.get("head_commit", {})
            if not head_commit:
                commits = payload.get("commits", [])
                head_commit = commits[-1] if commits else {}
            
            if not head_commit:
                return None
            
            # Extract branch from ref
            ref = payload.get("ref", "")
            branch = ref.replace("refs/heads/", "")
            
            # Get files changed
            files_added = head_commit.get("added", [])
            files_modified = head_commit.get("modified", [])
            files_removed = head_commit.get("removed", [])
            all_files = files_added + files_modified + files_removed
            
            # Infer affected services from file paths
            affected_services = self._infer_services(all_files)
            
            return ChangeEvent(
                tenant_id=self.tenant_id,
                source=VendorSource.GITHUB,
                vendor_event_id=payload.get("delivery", head_commit.get("id", "")),
                repository=repo_name,
                branch=branch,
                commit_sha=head_commit.get("id", ""),
                commit_message=head_commit.get("message", "")[:500],
                author=head_commit.get("author", {}).get("username"),
                timestamp=datetime.fromisoformat(
                    head_commit.get("timestamp", "").replace("Z", "+00:00")
                ),
                affected_services=affected_services,
                files_changed=all_files[:100],  # Limit stored files
                deploy_type="push",
            )
            
        except Exception:
            return None
    
    def handle_deployment(self, payload: dict) -> Optional[ChangeEvent]:
        """
        Handle deployment event.
        
        Maps to ChangeEvent with deployment details.
        """
        try:
            deployment = payload.get("deployment", {})
            repo = payload.get("repository", {})
            
            # Determine deploy type
            task = deployment.get("task", "deploy")
            env = deployment.get("environment", "production")
            
            if "rollback" in task.lower():
                deploy_type = "rollback"
            elif "hotfix" in task.lower():
                deploy_type = "hotfix"
            else:
                deploy_type = "deploy"
            
            return ChangeEvent(
                tenant_id=self.tenant_id,
                source=VendorSource.GITHUB,
                vendor_event_id=str(deployment.get("id", "")),
                repository=repo.get("full_name", ""),
                branch=deployment.get("ref", "main"),
                commit_sha=deployment.get("sha", ""),
                commit_message=deployment.get("description", ""),
                author=payload.get("sender", {}).get("login"),
                timestamp=datetime.fromisoformat(
                    deployment.get("created_at", "").replace("Z", "+00:00")
                ),
                affected_services=[env],  # Use environment as service hint
                deploy_type=deploy_type,
            )
            
        except Exception:
            return None
    
    def handle_deployment_status(self, payload: dict) -> Optional[ChangeEvent]:
        """
        Handle deployment_status event.
        
        Only process completed deployments.
        """
        status = payload.get("deployment_status", {}).get("state")
        
        if status != "success":
            return None
        
        return self.handle_deployment(payload)
    
    def _infer_services(self, files: list[str]) -> list[str]:
        """
        Infer affected services from file paths.
        
        Simple heuristic: look for service-like directory names.
        """
        services = set()
        
        service_indicators = [
            "services/",
            "apps/",
            "packages/",
            "src/",
        ]
        
        for file_path in files:
            lower_path = file_path.lower()
            
            for indicator in service_indicators:
                if indicator in lower_path:
                    # Extract the part after the indicator
                    idx = lower_path.index(indicator) + len(indicator)
                    remaining = file_path[idx:]
                    
                    # Get first directory
                    parts = remaining.split("/")
                    if parts and parts[0]:
                        services.add(parts[0])
                    break
        
        return list(services)[:10]  # Limit to 10 services


# =============================================================================
# CONVENIENCE FUNCTIONS
# =============================================================================

def process_github_webhook(
    tenant_id: UUID,
    event_type: str,
    payload: dict,
) -> Optional[ChangeEvent]:
    """
    Process a GitHub webhook event.
    
    Args:
        tenant_id: Tenant UUID
        event_type: GitHub event type (push, deployment, etc.)
        payload: Webhook payload
    
    Returns:
        ChangeEvent or None if not relevant
    """
    handler = GitHubWebhookHandler(tenant_id)
    
    if event_type == "push":
        return handler.handle_push(payload)
    elif event_type == "deployment":
        return handler.handle_deployment(payload)
    elif event_type == "deployment_status":
        return handler.handle_deployment_status(payload)
    
    return None
