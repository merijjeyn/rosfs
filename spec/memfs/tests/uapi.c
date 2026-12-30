// Compile with -I pointing at the header from the test kernel's source archive.
#include <stddef.h>
#include "fuse.h"
#define check(x) _Static_assert(x, #x)
#define size(t,n) check(sizeof(struct fuse_##t) == n)
#define at(t,f,n) check(offsetof(struct fuse_##t, f) == n)
check(FUSE_KERNEL_VERSION == 7 && FUSE_KERNEL_MINOR_VERSION == 41);
check(FUSE_UNIQUE_RESEND == (1ULL << 63) && FUSE_NOTIFY_RESEND == 7);
check(FUSE_NOTIFY_INVAL_ENTRY == 3 && FUSE_NOTIFY_INVAL_INODE == 2);
check(FOPEN_KEEP_CACHE == 2 && FUSE_EXPIRE_ONLY == 1);
check((FUSE_ASYNC_READ | FUSE_BIG_WRITES | FUSE_DO_READDIRPLUS | FUSE_READDIRPLUS_AUTO |
       FUSE_NO_OPEN_SUPPORT | FUSE_PARALLEL_DIROPS | FUSE_MAX_PAGES | FUSE_CACHE_SYMLINKS |
       FUSE_EXPLICIT_INVAL_DATA | FUSE_HANDLE_KILLPRIV_V2 | FUSE_INIT_EXT |
       FUSE_HAS_EXPIRE_ONLY | FUSE_HAS_RESEND) == 0x8852c66021ULL);
size(in_header,40); at(in_header,total_extlen,36); size(out_header,16);
size(getattr_in,16); size(forget_in,8); size(forget_one,16); size(batch_forget_in,8);
size(setattr_in,88); at(setattr_in,mode,68); at(setattr_in,uid,76); at(setattr_in,mtimensec,60);
size(mknod_in,16); size(mkdir_in,8); size(rename_in,8); size(rename2_in,16); size(link_in,8);
size(open_in,8); size(open_out,16); size(read_in,40); size(write_in,40); size(write_out,8);
at(read_in,flags,32); at(write_in,flags,32); at(write_in,write_flags,20); at(write_in,size,16);
size(fsync_in,16); size(release_in,24); size(flush_in,24); size(getxattr_in,8);
check(FUSE_COMPAT_SETXATTR_IN_SIZE == 8);
size(init_in,64); size(init_out,64); at(init_out,flags2,32); at(init_out,max_pages,28);
size(create_in,16); size(interrupt_in,8); size(syncfs_in,8); size(notify_retrieve_in,40);
size(attr_out,104); size(attr,88); size(entry_out,128); size(statfs_out,80);
at(dirent,name,24); at(direntplus,dirent.name,152); check(FUSE_REC_ALIGN(25) == 32);
size(notify_inval_inode_out,24); size(notify_inval_entry_out,16);
check(FUSE_LOOKUP==1 && FUSE_FORGET==2 && FUSE_GETATTR==3 && FUSE_SETATTR==4 && FUSE_READLINK==5 && FUSE_SYMLINK==6);
check(FUSE_MKNOD==8 && FUSE_MKDIR==9 && FUSE_UNLINK==10 && FUSE_RMDIR==11 && FUSE_RENAME==12 && FUSE_LINK==13);
check(FUSE_OPEN==14 && FUSE_READ==15 && FUSE_WRITE==16 && FUSE_STATFS==17 && FUSE_RELEASE==18 && FUSE_FSYNC==20);
check(FUSE_SETXATTR==21 && FUSE_GETXATTR==22 && FUSE_LISTXATTR==23 && FUSE_REMOVEXATTR==24 && FUSE_FLUSH==25);
check(FUSE_INIT==26 && FUSE_OPENDIR==27 && FUSE_READDIR==28 && FUSE_RELEASEDIR==29 && FUSE_FSYNCDIR==30);
check(FUSE_CREATE==35 && FUSE_INTERRUPT==36 && FUSE_DESTROY==38 && FUSE_NOTIFY_REPLY==41 && FUSE_BATCH_FORGET==42);
check(FUSE_READDIRPLUS==44 && FUSE_RENAME2==45 && FUSE_SYNCFS==50);
